"""
Context: Syndicate Simulation System
See: docs/ai_context/architecture.md

Role:
- Central odds refresh orchestrator that dispatches sport-specific source commands.

Constraints:
- State-driven execution
- Avoid redundant computation
"""

from __future__ import annotations

import atexit
import argparse
import gc
import json
import os
import re
import subprocess
import sys
import shutil
import threading
import time
import traceback
import faulthandler
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import as_completed
from threading import enumerate as enumerate_threads
from threading import Lock
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

try:
    import psutil
except Exception:  # pragma: no cover - psutil is optional in local test environments
    psutil = None


REPO_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = REPO_ROOT.parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared.odds_control_plane import write_odds_control_plane_snapshot
from syndicate.features.shared.publish_parity import build_publish_parity_summary
from syndicate.features.shared.odds_refresh_tracking import sync_sport_post_refresh_tracking
from syndicate.features.shared.manifest import publish_sport_manifest
from syndicate.features.shared.refresh_state_store import data_root
from syndicate.features.shared.memory_observability import log_all_process_memory
from syndicate.features.shared.memory_observability import log_runtime_memory
from syndicate.features.mlb.sources import available_daily_summary_dates as mlb_available_daily_summary_dates
from syndicate.features.nba.sources import available_dates as nba_available_dates
from syndicate.features.ncaab.sources import available_dates as ncaab_available_dates
from syndicate.features.ncaaf.sources import default_season as ncaaf_default_season
from syndicate.features.ncaaf.sources import week_summaries as ncaaf_week_summaries
from syndicate.features.nfl.sources import latest_season as nfl_latest_season
from syndicate.features.nfl.sources import preseason_target_week as nfl_preseason_target_week
from syndicate.features.nfl.sources import week_summaries as nfl_week_summaries
from syndicate.features.nhl.sources import available_dates as nhl_available_dates
from syndicate.features.soccer.sources import active_leagues_for_date as soccer_active_leagues_for_date
from syndicate.features.soccer.sources import default_season as soccer_default_season
from syndicate.features.soccer.sources import default_week as soccer_default_week
from syndicate.features.soccer.sources import league_has_sim as soccer_league_has_sim
from syndicate.features.soccer.uefa_projections import uefa_projections_enabled as soccer_uefa_projections_enabled
from syndicate.features.soccer.sources import week_date_list as soccer_week_date_list
from syndicate.features.soccer.features.schedule import season_date_range as soccer_season_date_range
from syndicate.features.shared.timezone import central_today
from syndicate.features.wnba.sources import available_dates as wnba_available_dates
from syndicate.features.shared.service_identity import service_marker


_PUBLISH_MANIFEST_LOCK = Lock()

_DEFAULT_INTERVAL_MARKETS = "h2h,spreads,totals,spreads_h1,totals_h1,spreads_h2,totals_h2"
# Women's college basketball plays four quarters (lane wncaab-module, 2026-11-02): the fetcher asks a
# per-event segment only while it is open (`refresh_ncaab_odds_history._SEGMENT_WINDOWS_MINUTES`).
_DEFAULT_WNCAAB_MARKETS = (
    "h2h,spreads,totals,spreads_q1,totals_q1,spreads_q2,totals_q2,spreads_q3,totals_q3,"
    "spreads_q4,totals_q4,spreads_h1,totals_h1,spreads_h2,totals_h2"
)
# #125 follow-up, 2026-07-29: this used to be "h2h,spreads,totals" -- unlike
# NBA/NCAAB (_effective_markets -> _DEFAULT_INTERVAL_MARKETS above), WNBA's
# bulk scheduled fetch never requested spreads_h1/totals_h1/spreads_h2/
# totals_h2 at all, so the "Current half" live-lens segment could never
# have a real period line from this path -- confirmed live: period_totals/
# period_spreads came back empty for every WNBA game all night. Brought to
# parity with NBA/NCAAB's half-period markets; quarter markets are
# deliberately NOT added here, matching that same precedent (this repo's
# bulk-refresh cadence doesn't fetch quarter-level odds for any basketball
# sport, likely a real cost/availability tradeoff, not an oversight -- see
# #15/#16's OddsAPI budget findings). Quarter-level data still depends on
# the separate live on-demand fast-path (_live_oddsapi_period_totals_for_game).
_WNBA_GAME_MARKETS = "h2h,spreads,totals,spreads_h1,totals_h1,spreads_h2,totals_h2"
_WNBA_PLAYER_PROP_MARKETS = "player_points,player_rebounds,player_assists,player_points_rebounds_assists,player_threes,player_steals,player_blocks,player_turnovers,player_points_rebounds,player_points_assists,player_rebounds_assists,player_double_double,player_triple_double"
# game_odds_{date}.csv / game_cards_{date}.csv are built to parse h2h/spreads/totals
# rows out of the same per-event snapshot as player props (see
# _build_local_game_cards_artifact in refresh_wnba_oddsapi_props.py) -- without
# these markets in the fetch request, moneyline/spread/total stay permanently
# empty even though the parsing logic is already there.
_WNBA_DEFAULT_MARKETS = f"{_WNBA_GAME_MARKETS},{_WNBA_PLAYER_PROP_MARKETS}"
# NBA asks for the same player-prop markets `[2026-10-03, lane
# nba-layer2-projections, user decision "Add all 13 prop markets"; a recorded
# cross-lane write into lane nhl-live-sweep-fast's file, user-authorised]`. It
# used to take `_effective_markets` -> game + half lines ONLY, so the fetcher's
# own player-prop default never applied: the fleet's 2026-10-04 NBA quote log
# held 234 game quotes and 0 props, the producer logged "no player-prop lines
# offered" every hour, and no NBA prop could reach the board while the SmartSim
# wrote a ladder for every player. A day whose books post no props still
# returns game lines only.
_NBA_DEFAULT_MARKETS = f"{_DEFAULT_INTERVAL_MARKETS},{_WNBA_PLAYER_PROP_MARKETS}"
_DEFAULT_REFRESH_STEP_TIMEOUT_SECONDS = 1800
# ONE SPORT'S HUNG CHILD MUST NOT TAKE THE WHOLE LIVE ODDS LANE `[2026-11-17, lane
# odds-lane-sport-deadline]`. Measured on the fleet 11-18 01:21-02:55Z: three live
# sweeps in a row ran `refresh_nhl_oddsapi.py` in full mode (generation due), its
# lineup collection made ~6 NHL stats-REST calls per slate team (28 teams) while that
# API answered in 21-44 s or 520, and the child sat at its 1,800 s timeout. The
# TimeoutExpired then escaped `_run_command` / `_run_sport_refresh` / `_build_summary`
# to main, so the run died rc 1: the sports after NHL in the serial order never ran,
# NBA's finished result was dropped from the manifest, and 25 of 28 live sweeps
# 01:21-02:36Z were refused `lane_busy`. Absent = ON, so a role restart loads it;
# `off` restores the old behaviour exactly (a timeout raises, NHL generation runs
# inline in full mode, no cooldown). Env is built at fleet `up`, so `off` needs a
# drained down/up.
_ODDS_LANE_STEP_DEADLINE_ENV = "SYNDICATE_ODDS_LANE_STEP_DEADLINE"
# NHL's live generation step, run AFTER every sport's odds with its own deadline. The
# 900 s default sits above every live NHL generation measured 11-13..11-17 but one:
# the whole full step (odds ~46 s + generation) was p50 351 s, p90 545 s, max 987 s
# over 60 live runs.
_NHL_LIVE_GENERATION_DEADLINE_DEFAULT_SECONDS = 900
# THE SAME SPLIT FOR A PREGAME SWEEP `[2026-11-18, lane odds-lane-sport-deadline, user
# "Yes, build it"]`. A pregame sweep still ran NHL's full step inline: odds + generation
# under the 1,800 s run-wide timeout only, with no cooldown, so a stats-API stall before
# puck drop could hold the live odds lane 30 min on EVERY pregame sweep (~31 min apart).
# Measured 11-13..11-18: 258 pregame full NHL steps, p50 218 s (live odds lane) / 331 s
# (direct), max 807 s, 0 over 900 s, ok 255 of 258 -- so the 900 s default cuts no
# measured healthy generation. Absent = ON; it also needs `_ODDS_LANE_STEP_DEADLINE_ENV`
# on (the deferred runner exists only then). `off` restores the inline full step.
_NHL_PREGAME_GENERATION_SPLIT_ENV = "SYNDICATE_NHL_PREGAME_GENERATION_SPLIT"
_NHL_PREGAME_GENERATION_DEADLINE_ENV = "SYNDICATE_NHL_PREGAME_GENERATION_DEADLINE_SECONDS"
_NHL_PREGAME_GENERATION_DEADLINE_DEFAULT_SECONDS = 900
_STEP_TIMEOUT_STDOUT_TAIL_CHARS = 800
_ALL_PROCESS_MEMORY_HEARTBEAT_SECONDS = 60
_MEMORY_TRACE_LAST_RSS_BYTES: int | None = None
_SPORT_REFRESH_REQUIRED_ARTIFACTS = ("snapshot", "snapshot_alias", "game_slate", "predictions", "board_contract", "manifest")
_SPORT_REFRESH_OPTIONAL_ARTIFACTS = ("smart_sim", "recommendations", "edges", "live_lens", "advanced_analytics", "simulation_detail")
_ALL_PROCESS_MEMORY_HEARTBEAT_STOP = threading.Event()


def _parse_utc_timestamp(value: str | None) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _elapsed_seconds(started_at: str, finished_at: str | None = None) -> int | None:
    started = _parse_utc_timestamp(started_at)
    if started is None:
        return None
    finished = _parse_utc_timestamp(finished_at) or datetime.now(timezone.utc)
    elapsed = int((finished - started).total_seconds())
    return elapsed if elapsed >= 0 else 0


@dataclass(frozen=True)
class RefreshStep:
    name: str
    phases: tuple[str, ...]
    cwd: Path
    command: tuple[str, ...]
    env_updates: dict[str, str] | None = None
    description: str | None = None
    #: Which `--mode` values this step runs under. `None` means EVERY mode,
    #: which is exactly today's behaviour and is why every existing step can
    #: stay untouched -- a step only opts IN to being mode-scoped.
    #:
    #: WHY THIS EXISTS (`ncaaf-live-cadence`, 2026-09-03). Phase already lets a
    #: step say WHEN it belongs; nothing let it say HOW EXPENSIVE it is. NCAAF's
    #: three steps differ by three orders of magnitude in cost:
    #:
    #:     ncaaf_game_lines_oddsapi     1 OddsAPI request   (9 credits at
    #:                                  regions us,eu,us_ex -- billed per
    #:                                  REQUEST, 3 credits per region)
    #:     ncaaf_player_props_oddsapi   ~130 events x 9 markets = ~1,170
    #:                                  requests, billed per EVENT per market
    #:
    #: Measured on production 2026-09-03T22:50Z, `/api/ops/oddsapi/quota`:
    #: ncaaf has made **113,843 calls for 9,495 credits** -- nearly free today
    #: only because OddsAPI returns no props for most college events and an
    #: empty response is not billed. The CALLS are real regardless, and they are
    #: why an NCAAF-inclusive sweep takes minutes.
    #:
    #: So the cheap half was hostage to the expensive half: the only way to
    #: refresh an NCAAF price was to run the prop sweep too. Mode scoping lets a
    #: `mode="fast"` launch take the price and leave the props, which is what
    #: makes a short NCAAF cadence affordable at all.
    #:
    #: NOT A BEHAVIOUR CHANGE IN PRODUCTION: `SYNDICATE_LIVE_ODDS_REFRESH_MODE`
    #: reads `full` on both workers (verified live via the Render env-vars API
    #: 2026-09-03), so every existing sweep keeps every step it has today.
    modes: tuple[str, ...] | None = None
    #: `odds-lane-sport-deadline`: a deadline for THIS step, tighter than the run-wide
    #: `SYNDICATE_REFRESH_STEP_TIMEOUT_SECONDS`. Honoured only while the switch is on.
    timeout_seconds: float | None = None
    #: A file written when this step hits its deadline (a cooldown its builder reads).
    timeout_marker: str | None = None
    #: Run after EVERY sport's own steps, so a long non-odds step cannot keep the
    #: sports after it in the serial order waiting for their odds.
    deferred: bool = False


@dataclass(frozen=True)
class SportSpec:
    slug: str
    source_repo_name: str
    mirror_script_name: str
    step_builder: Callable[[argparse.Namespace], list[RefreshStep]]
    ingest_contract_kind: str
    ingest_contract_notes: str = ""
    notes: str = ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _memory_trace_enabled() -> bool:
    return str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MEMORY_TRACE") or "").strip().lower() in {"1", "true", "yes", "on"}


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


def _object_summary(value: Any, *, name: str) -> dict[str, Any]:
    summary: dict[str, Any] = {"name": name, "type": type(value).__name__}
    try:
        summary["shallow_size_bytes"] = int(sys.getsizeof(value))
    except Exception:
        summary["shallow_size_bytes"] = None
    try:
        summary["len"] = len(value) if hasattr(value, "__len__") else None
    except Exception:
        summary["len"] = None
    return summary


def _largest_gc_object_summary() -> dict[str, Any] | None:
    largest: dict[str, Any] | None = None
    largest_size = -1
    try:
        for obj in gc.get_objects():
            try:
                size = sys.getsizeof(obj)
            except Exception:
                continue
            if size <= largest_size:
                continue
            largest_size = size
            largest = {
                "type": type(obj).__name__,
                "size_bytes": int(size),
            }
            try:
                if hasattr(obj, "__len__"):
                    largest["len"] = len(obj)
            except Exception:
                pass
    except Exception:
        return None
    return largest


def _largest_gc_container_summary(container_type: type[Any]) -> dict[str, Any] | None:
    largest: dict[str, Any] | None = None
    largest_size = -1
    try:
        for obj in gc.get_objects():
            if not isinstance(obj, container_type):
                continue
            try:
                size = sys.getsizeof(obj)
            except Exception:
                continue
            if size <= largest_size:
                continue
            largest_size = size
            largest = {"type": type(obj).__name__, "size_bytes": int(size)}
            try:
                if hasattr(obj, "__len__"):
                    largest["len"] = len(obj)
            except Exception:
                pass
    except Exception:
        return None
    return largest


def _phase_memory_snapshot() -> dict[str, Any]:
    return {
        "rss_bytes": _rss_bytes(),
        "largest_gc_object": _largest_gc_object_summary(),
        "largest_list": _largest_gc_container_summary(list),
        "largest_dict": _largest_gc_container_summary(dict),
    }


def _extract_count_candidates(text: str | None) -> dict[str, int]:
    if not isinstance(text, str) or not text:
        return {}
    patterns = {
        "rows_loaded": r'"rows_loaded"\s*:\s*(\d+)',
        "loaded_rows": r'"loaded_rows"\s*:\s*(\d+)',
        "row_count": r'"row_count"\s*:\s*(\d+)',
        "games_loaded": r'"games_loaded"\s*:\s*(\d+)',
        "odds_history_rows": r'"odds_history_rows"\s*:\s*(\d+)',
        "payload_rows": r'"payload_rows"\s*:\s*(\d+)',
    }
    counts: dict[str, int] = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, text)
        if match:
            try:
                counts[key] = int(match.group(1))
            except Exception:
                continue
    return counts


def _rows_loaded_total(row_counts: dict[str, Any] | None) -> int | None:
    if not isinstance(row_counts, dict):
        return None
    total = 0
    found = False
    for value in row_counts.values():
        try:
            total += int(value)
            found = True
        except Exception:
            continue
    return total if found else None


def _step_rows_loaded(step_result: dict[str, Any] | None) -> int | None:
    if not isinstance(step_result, dict):
        return None
    row_counts = step_result.get("row_counts")
    return _rows_loaded_total(row_counts if isinstance(row_counts, dict) else None)


def _sport_rows_loaded(sport_result: dict[str, Any]) -> int | None:
    refresh_steps = sport_result.get("refresh_steps")
    if not isinstance(refresh_steps, list):
        return None
    total = 0
    found = False
    for step_result in refresh_steps:
        rows = _step_rows_loaded(step_result if isinstance(step_result, dict) else None)
        if rows is None:
            continue
        total += int(rows)
        found = True
    return total if found else None


def _log_memory(stage: str, **extra: Any) -> None:
    if not _memory_trace_enabled():
        return
    global _MEMORY_TRACE_LAST_RSS_BYTES
    before = extra.pop("before", None)
    after = extra.pop("after", None)
    snapshot = after if isinstance(after, dict) else before if isinstance(before, dict) else _phase_memory_snapshot()
    payload: dict[str, Any] = {
        "stage": stage,
        **extra,
    }
    payload.update({key: value for key, value in snapshot.items() if value is not None})
    if isinstance(before, dict):
        payload["memory_before"] = before
    if isinstance(after, dict):
        payload["memory_after"] = after
    current_rss = snapshot.get("rss_bytes") if isinstance(snapshot, dict) else None
    if isinstance(before, dict) and isinstance(after, dict):
        before_rss = before.get("rss_bytes")
        after_rss = after.get("rss_bytes")
        if isinstance(before_rss, int) and isinstance(after_rss, int):
            payload["rss_delta_bytes"] = int(after_rss - before_rss)
            payload["rss_growth_ratio"] = round(after_rss / before_rss, 4) if before_rss > 0 else None
    elif isinstance(current_rss, int) and isinstance(_MEMORY_TRACE_LAST_RSS_BYTES, int):
        payload["rss_delta_from_previous_bytes"] = int(current_rss - _MEMORY_TRACE_LAST_RSS_BYTES)
    if isinstance(current_rss, int):
        _MEMORY_TRACE_LAST_RSS_BYTES = current_rss
    print(f"LIVE_ODDS_WORKER_MEMORY {json.dumps(payload, default=str, sort_keys=True)}", file=sys.stderr, flush=True)


def _dump_child_runtime_state(*, label: str) -> None:
    current_process = None
    child_processes: list[dict[str, Any]] = []
    if psutil is not None:
        try:
            current_process = psutil.Process()
            for child in current_process.children(recursive=True):
                try:
                    child_processes.append(
                        {
                            "pid": child.pid,
                            "ppid": child.ppid(),
                            "name": child.name(),
                            "status": child.status(),
                            "cmdline": child.cmdline(),
                        }
                    )
                except Exception as child_exc:
                    child_processes.append({"pid": child.pid, "error": f"{type(child_exc).__name__}: {child_exc}"})
        except Exception as exc:
            child_processes.append({"error": f"{type(exc).__name__}: {exc}"})

    threads = enumerate_threads()
    thread_snapshot = [
        {
            "name": thread.name,
            "daemon": thread.daemon,
            "alive": thread.is_alive(),
        }
        for thread in threads
    ]
    print(
        f"[refresh_odds_sources] RUNTIME_SNAPSHOT label={label} ts={_utc_now()} pid={os.getpid()} ppid={os.getppid()} child_count={len(child_processes)}",
        file=sys.stderr,
        flush=True,
    )
    print(f"[refresh_odds_sources] THREADS label={label} data={json.dumps(thread_snapshot, default=str)}", file=sys.stderr, flush=True)
    print(f"[refresh_odds_sources] CHILD_PROCESSES label={label} data={json.dumps(child_processes, default=str)}", file=sys.stderr, flush=True)


def _dump_main_thread_stack(*, label: str) -> None:
    main_thread = threading.main_thread()
    frame = sys._current_frames().get(main_thread.ident) if main_thread.ident is not None else None
    if frame is None:
        print(
            f"[refresh_odds_sources] MAIN_THREAD_STACK label={label} ts={_utc_now()} pid={os.getpid()} status=unavailable",
            file=sys.stderr,
            flush=True,
        )
        return

    stack = traceback.extract_stack(frame)
    current = stack[-1] if stack else None
    frame_payload = {
        "function": current.name if current is not None else None,
        "file": current.filename if current is not None else None,
        "line": current.lineno if current is not None else None,
    }
    print(
        f"[refresh_odds_sources] MAIN_THREAD_STACK label={label} ts={_utc_now()} pid={os.getpid()} frame={json.dumps(frame_payload, sort_keys=True)} stack={json.dumps([str(item) for item in stack])}",
        file=sys.stderr,
        flush=True,
    )


def _start_json_watchdog(*, label: str, delay_seconds: int = 10) -> None:
    started_at = _utc_now()

    def _watchdog() -> None:
        time.sleep(delay_seconds)
        print(
            f"[refresh_odds_sources] JSON_WATCHDOG ts={_utc_now()} started_at={started_at} label={label} pid={os.getpid()}",
            file=sys.stderr,
            flush=True,
        )
        _dump_child_runtime_state(label=f"watchdog:{label}")
        _dump_main_thread_stack(label=f"watchdog:{label}")
        faulthandler.dump_traceback(file=sys.stderr, all_threads=True)

    threading.Thread(target=_watchdog, name=f"json-watchdog:{label}", daemon=True).start()


def _stop_all_process_memory_heartbeat() -> None:
    _ALL_PROCESS_MEMORY_HEARTBEAT_STOP.set()


def _start_all_process_memory_heartbeat(*, label: str, interval_seconds: int = _ALL_PROCESS_MEMORY_HEARTBEAT_SECONDS) -> None:
    if interval_seconds <= 0:
        return

    started_at = _utc_now()

    def _heartbeat() -> None:
        next_tick = time.monotonic() + interval_seconds
        while not _ALL_PROCESS_MEMORY_HEARTBEAT_STOP.wait(max(0.0, next_tick - time.monotonic())):
            log_all_process_memory(
                "heartbeat",
                label=label,
                pid=os.getpid(),
                started_at=started_at,
                interval_seconds=int(interval_seconds),
            )
            next_tick += interval_seconds

    threading.Thread(target=_heartbeat, name=f"all-process-memory-heartbeat:{label}", daemon=True).start()


def _source_root_env_var(slug: str) -> str:
    return f"SYNDICATE_SOURCE_ROOT_{slug.upper()}"


def _hosted_data_root() -> Path:
    return data_root()


def _hosted_data_source_root(slug: str) -> Path:
    return _hosted_data_root() / f"{slug}_source"


def _render_data_root_text() -> str | None:
    value = str(os.environ.get("SYNDICATE_DATA_ROOT") or "").strip()
    return value or None


def _source_repo_root(slug: str, source_repo_name: str) -> Path:
    override = str(os.environ.get(_source_root_env_var(slug)) or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    hosted_root = _hosted_data_source_root(slug)
    if hosted_root.exists() or _render_data_root_text():
        return hosted_root.resolve()
    return (WORKSPACE_ROOT / source_repo_name).resolve()


def _looks_usable_python(path_text: str | None) -> bool:
    candidate = str(path_text or "").strip()
    if not candidate:
        return False
    lowered = candidate.lower()
    if "windowsapps" in lowered:
        return False
    return Path(candidate).exists()


def _venv_python(source_root: Path) -> str:
    override = str(os.environ.get("SYNDICATE_PYTHON_EXE") or "").strip()
    if _looks_usable_python(override):
        return override
    if _looks_usable_python(sys.executable):
        return str(sys.executable)
    for candidate in (
        Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python311" / "python.exe",
        Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python311-arm64" / "python.exe",
    ):
        if candidate.exists():
            return str(candidate)
    candidate = source_root / ".venv" / "Scripts" / "python.exe"
    if _looks_usable_python(str(candidate)):
        return str(candidate)
    return sys.executable or "python"


def _powershell() -> str:
    override = str(os.environ.get("SYNDICATE_POWERSHELL_EXE") or "").strip()
    if override:
        return override
    if os.name == "nt":
        return "powershell.exe"
    for candidate in ("pwsh", "powershell"):
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return "pwsh"


def _merge_pythonpath(existing: str | None, extra: str) -> str:
    if existing:
        return extra + os.pathsep + existing
    return extra


def _json_payload(data: dict[str, Any]) -> str:
    return json.dumps(data, separators=(",", ":"))


def _date_span(values: Sequence[str]) -> dict[str, Any]:
    cleaned = sorted({str(value).strip() for value in values if str(value).strip()})
    return {
        "count": len(cleaned),
        "earliest": cleaned[0] if cleaned else None,
        "latest": cleaned[-1] if cleaned else None,
        "dates": cleaned,
    }


def _week_span(values: Sequence[int], *, season_label: str | None = None) -> dict[str, Any]:
    cleaned = sorted({int(value) for value in values if str(value).strip()})
    label = season_label or "season"
    return {
        "count": len(cleaned),
        "earliest": f"{label} Week {cleaned[0]}" if cleaned else None,
        "latest": f"{label} Week {cleaned[-1]}" if cleaned else None,
        "weeks": cleaned,
    }


def _coverage_report_for_sport(sport: str, *, requested_date: str) -> dict[str, Any]:
    slug = str(sport or "").strip().lower()
    today_text = str(requested_date or "").strip()
    coverage_kind = "dates"
    if slug == "mlb":
        span = _date_span(mlb_available_daily_summary_dates())
    elif slug == "nba":
        span = _date_span(nba_available_dates())
    elif slug == "wnba":
        span = _date_span(wnba_available_dates())
    elif slug == "nhl":
        span = _date_span(nhl_available_dates())
    elif slug == "ncaab":
        span = _date_span(ncaab_available_dates())
    elif slug == "wncaab":
        # No mirror and no historical bundle: the quote log is the only record.
        span = _date_span([])
    elif slug == "nfl":
        season = nfl_latest_season()
        weeks = [item.get("week") for item in nfl_week_summaries() if int(item.get("season") or 0) == int(season)]
        span = _week_span([int(value) for value in weeks if value is not None], season_label=str(season))
        coverage_kind = "weeks"
    elif slug == "ncaaf":
        season = ncaaf_default_season()
        weeks = [item.get("week") for item in ncaaf_week_summaries() if int(item.get("season") or season) == int(season) and item.get("has_data")]
        span = _week_span([int(value) for value in weeks if value is not None], season_label=str(season))
        coverage_kind = "weeks"
    else:
        span = {"count": 0, "earliest": None, "latest": None}

    latest_value = span.get("latest")
    future_available = bool(latest_value and today_text and coverage_kind == "dates" and str(latest_value) > today_text)
    return {
        "sport": slug,
        "requested_date": today_text or None,
        "coverage_kind": coverage_kind,
        "earliest_collected": span.get("earliest"),
        "latest_collected": span.get("latest"),
        "count": int(span.get("count") or 0),
        "future_available": future_available,
        "details": span,
    }


def _build_odds_coverage_audit(*, requested_date: str) -> dict[str, Any]:
    sports = list(REGISTRY.keys())
    sport_reports = [_coverage_report_for_sport(sport, requested_date=requested_date) for sport in sports]
    future_supported = [item["sport"] for item in sport_reports if item.get("future_available")]
    return {
        "requested_date": requested_date,
        "sports": sport_reports,
        "future_supported_sports": future_supported,
        "all_sports_have_future_coverage": len(future_supported) == len(sport_reports) and bool(sport_reports),
    }


def _infer_nfl_context(source_root: Path | None, artifact_root: Path, season: int | None, week: int | None) -> tuple[int, int]:
    if season is not None and week is not None:
        return int(season), int(week)
    # A fallback to source_root / "nfl_compare" / "data" / "current_week.json"
    # (the external NFL-Betting sibling repo) used to live here. Removed
    # 2026-08-05, confirmed dead: unreachable in every real environment
    # this runs in (artifact_root/current_week.json already exists locally
    # and on Render, so the fallback branch never fired), and even the one
    # real sibling checkout on disk doesn't contain that file -- it's
    # frozen at the completed 2025 season with no 2026 activity. NFL
    # ingestion is fully local/Syndicate-owned going forward.
    current_week_path = artifact_root / "current_week.json"
    payload: dict[str, Any] = {}
    if current_week_path.exists():
        try:
            payload = json.loads(current_week_path.read_text(encoding="utf-8"))
        except Exception:
            payload = {}
    from syndicate.features.shared.football_season import football_season

    resolved_season = int(season if season is not None else payload.get("season") or football_season())
    if week is not None:
        resolved_week = int(week)
    else:
        # current_week.json is rewritten by the NFL refresh runner itself
        # (_ensure_current_week_file), so preferring it here is a fixed
        # point that pins the whole autorun to the same week all season.
        # The real schedule (first week with an unplayed game) outranks it.
        target_week: int | None
        try:
            from syndicate.features.nfl.sources import nfl_target_week

            target_week = nfl_target_week(resolved_season)
        except Exception:
            target_week = None
        resolved_week = int(target_week if target_week is not None else payload.get("week") or 1)
    return resolved_season, resolved_week


def _build_mlb_steps(args: argparse.Namespace) -> list[RefreshStep]:
    source_root = REPO_ROOT / "data" / "mlb_source"
    python_exe = _venv_python(REPO_ROOT)
    artifact_root = _local_source_artifact_root("mlb")
    return [
        RefreshStep(
            name="mlb_oddsapi_refresh",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=(
                python_exe,
                "scripts/refresh_mlb_oddsapi.py",
                "--date",
                args.date,
                "--source-root",
                str(source_root),
                "--artifact-root",
                str(artifact_root),
                "--regions",
                args.regions,
                "--overwrite",
                "on",
            ),
            description="Refresh MLB markets and live-lens artifacts into a Syndicate-owned bundle.",
        ),
    ]


def _build_nba_payload(args: argparse.Namespace, *, env_key: str) -> dict[str, str]:
    log_dir = _local_source_bundle_root("nba" if env_key == "NBA_BETTING_ODDSAPI_PROPS_JOB" else "wnba") / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"syndicate_refresh_oddsapi_props_{args.date}.log"
    payload = {
        "date_str": args.date,
        "regions": args.regions,
        "bookmakers": str(args.bookmakers or ""),
        "markets": str(args.markets or ""),
        "do_edges": True,
        "do_export": True,
        "do_push": False,
        "started_at": _utc_now(),
        "log_file": str(log_file),
    }
    return {env_key: _json_payload(payload)}


def _effective_markets(slug: str, requested_markets: str) -> str:
    cleaned = str(requested_markets or "").strip()
    if cleaned:
        return cleaned
    if slug in {"nba", "wnba", "ncaab"}:
        return _DEFAULT_INTERVAL_MARKETS
    if slug == "wncaab":
        return _DEFAULT_WNCAAB_MARKETS
    return ""


def _local_source_artifact_root(slug: str) -> Path:
    hosted_root = _render_data_root_text()
    if hosted_root:
        return Path(hosted_root).expanduser().resolve() / f"{slug}_source"
    return REPO_ROOT / "data" / f"{slug}_source" / "source_artifacts"


def _local_source_bundle_root(slug: str) -> Path:
    hosted_root = _render_data_root_text()
    if hosted_root:
        return Path(hosted_root).expanduser().resolve() / f"{slug}_source"
    return REPO_ROOT / "data" / f"{slug}_source"


def _post_refresh_root(spec: SportSpec) -> Path:
    if spec.slug == "mlb":
        return _local_mlb_bundle_root()
    if spec.slug in {"nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "soccer"}:
        return _local_source_bundle_root(spec.slug)
    return _source_repo_root(spec.slug, spec.source_repo_name)


def _is_vendor_tree(path: Path) -> bool:
    vendor_dir = (REPO_ROOT / "vendor").resolve()
    resolved = path.expanduser().resolve()
    return resolved == vendor_dir or vendor_dir in resolved.parents


def _basketball_source_root(slug: str) -> Path:
    override = str(os.environ.get(_source_root_env_var(slug)) or "").strip()
    if override:
        override_root = Path(override).expanduser().resolve()
        # With a data root configured, a vendor/ override is never a valid input
        # root: vendor/*/data is the ephemeral checkout (no injuries.csv, no
        # league_status), and the artifact root still resolves to the data root,
        # so the run copies vendor-built sims over production. That is what the
        # boot bootstrap did on the fleet 10-02..10-04.
        if _render_data_root_text() and _is_vendor_tree(override_root):
            hosted_root = _hosted_data_source_root(slug).resolve()
            print(
                f"[refresh_odds_sources] REFUSED {_source_root_env_var(slug)}={override_root}: a vendor/ tree is "
                f"never an input root when SYNDICATE_DATA_ROOT is set -- using {hosted_root}",
                flush=True,
            )
            return hosted_root
        return override_root
    hosted_root = _hosted_data_source_root(slug)
    if hosted_root.exists() or _render_data_root_text():
        return hosted_root.resolve()
    # The vendor/<league>_betting_repo fallback that sat here was removed (lane vendor-dead-paths-cleanup): the trees are deleted, and on a
    # dev checkout an ignored leftover dir would have won over the repo's own data bundle.
    return _local_source_bundle_root(slug)


def _local_mlb_bundle_root() -> Path:
    hosted_root = _render_data_root_text()
    if hosted_root:
        return Path(hosted_root).expanduser().resolve() / "mlb_source"
    return REPO_ROOT / "data" / "mlb_source"


def _source_root_resolution(spec: SportSpec) -> dict[str, Any]:
    if spec.slug == "mlb":
        chosen_root = _local_mlb_bundle_root()
        origin = "render_data_root" if _render_data_root_text() else "repo_data_root"
    elif spec.slug == "soccer":
        chosen_root = _local_source_bundle_root("soccer")
        origin = "render_data_root" if _render_data_root_text() else "repo_data_root"
    elif spec.slug in {"nba", "wnba"}:
        chosen_root = _basketball_source_root(spec.slug)
        origin = "render_data_root" if _render_data_root_text() else "repo_data_root"
    else:
        chosen_root = _source_repo_root(spec.slug, spec.source_repo_name)
        origin = "sport_env_override" if str(os.environ.get(_source_root_env_var(spec.slug)) or "").strip() else ("render_data_root" if _render_data_root_text() else "workspace_repo")

    return {
        "root": chosen_root,
        "root_text": str(chosen_root),
        "exists": chosen_root.exists(),
        "origin": origin,
        "render_data_root": _render_data_root_text(),
        "source_root_env_var": _source_root_env_var(spec.slug),
    }


def _build_nba_steps(args: argparse.Namespace) -> list[RefreshStep]:
    source_root = _basketball_source_root("nba")
    python_exe = _venv_python(REPO_ROOT)
    payload = _build_nba_payload(args, env_key="NBA_BETTING_ODDSAPI_PROPS_JOB")["NBA_BETTING_ODDSAPI_PROPS_JOB"]
    payload_data = json.loads(payload)
    artifact_root = _local_source_artifact_root("nba")
    markets = str(args.markets or "").strip() or _NBA_DEFAULT_MARKETS
    command = [
        python_exe,
        "scripts/refresh_nba_oddsapi_props.py",
        "--date",
        args.date,
        "--regions",
        args.regions,
        "--source-root",
        str(source_root),
        "--artifact-root",
        str(artifact_root),
        "--log-file",
        str(payload_data.get("log_file") or ""),
        "--started-at",
        str(payload_data.get("started_at") or ""),
        "--do-edges",
        "--do-export",
    ]
    if args.bookmakers:
        command.extend(["--bookmakers", str(args.bookmakers)])
    if markets:
        command.extend(["--markets", markets])
    return [
        RefreshStep(
            name="nba_oddsapi_props_job",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=tuple(command),
            description="Refresh NBA OddsAPI props snapshot, edges, and recommendations.",
        )
    ]


def _build_wnba_steps(args: argparse.Namespace) -> list[RefreshStep]:
    source_root = _basketball_source_root("wnba")
    python_exe = _venv_python(REPO_ROOT)
    payload = _build_nba_payload(args, env_key="WNBA_BETTING_ODDSAPI_PROPS_JOB")["WNBA_BETTING_ODDSAPI_PROPS_JOB"]
    payload_data = json.loads(payload)
    artifact_root = _local_source_artifact_root("wnba")
    markets = str(args.markets or "").strip() or _WNBA_DEFAULT_MARKETS
    command = [
        python_exe,
        "scripts/refresh_wnba_oddsapi_props.py",
        "--date",
        args.date,
        "--regions",
        args.regions,
        "--source-root",
        str(source_root),
        "--artifact-root",
        str(artifact_root),
        "--log-file",
        str(payload_data.get("log_file") or ""),
        "--started-at",
        str(payload_data.get("started_at") or ""),
        "--do-edges",
        "--do-export",
    ]
    if args.bookmakers:
        command.extend(["--bookmakers", str(args.bookmakers)])
    if markets:
        command.extend(["--markets", markets])
    # Tell the child WHICH CALLER'S CADENCE this run belongs to, so its reuse
    # guard can judge bundle freshness against that cadence rather than always
    # against the pregame sweep's.
    #
    # Measured 2026-08-21 (IND@DAL live): the WNBA live autorun fired every
    # ~4.3 min exactly as designed, and TEN CONSECUTIVE TICKS were declined
    # `reused_artifact_bundle` (19:45:30-19:56:24 CT, identical input_hash)
    # because the bundle was younger than the PREGAME bound -- so the child that
    # fetches and appends `book_quotes` never spawned, and the quote shard's
    # last-seen slot sat 36+ min cold. The autorun was correct; it was gated by
    # a bound belonging to a different caller.
    #
    # Only "live" is forwarded. `args.phase` is also "all" for a combined run,
    # which is NOT a live tick and must keep the pregame bound -- the child
    # defaults to pregame, so saying nothing is the safe branch.
    if str(getattr(args, "phase", "") or "").strip().lower() == "live":
        command.extend(["--phase", "live"])
    return [
        RefreshStep(
            name="wnba_oddsapi_props_job",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=tuple(command),
            description="Refresh WNBA OddsAPI props snapshot, edges, and recommendations.",
        )
    ]


def _nhl_days_ahead() -> int:
    """How many days PAST the slate date NHL generation also builds. Absent = 1.

    WHY ONE AND NOT ZERO, measured 2026-09-28 the evening before the NHL opener.
    `refresh_nhl_oddsapi.py`'s `_date_window(date, days_ahead)` builds only the
    dates it is handed and `--days-ahead` defaults to 0, so this step built
    exactly one date: the slate that had ALREADY happened. The NHL cards board
    renders saved prediction rows (`nhl/cards.py:351`), so with nothing built for
    tomorrow it served `games: 0` for the opener while the odds were entirely
    healthy -- 260 book-grid rows across all five games, 235 layer-2 candidates,
    every one in the `opportunity` lane.

    **That is indistinguishable from breakage to anyone looking at the board**,
    and it was reported as "NHL odds are missing" when no odds were missing. A
    board that structurally cannot show tomorrow's slate will be read as broken
    every evening of the season.

    ONE, not more: each extra day re-runs the whole per-date loop in
    `_run_owned_generation` -- slate inputs, predictions, recommendations AND a
    props sim -- so the cost is roughly linear in this number on a 2 GB service.
    `#241` is this repo's standing reminder that periodic worker work is never
    free.

    ENV-TUNABLE ON PURPOSE. If the doubled generation proves too expensive on a
    real slate, `SYNDICATE_NHL_DAYS_AHEAD=0` restores the old behaviour with no
    deploy. Absent means 1, and that is the code's decision, not the env's.
    """
    raw = str(os.environ.get("SYNDICATE_NHL_DAYS_AHEAD") or "").strip()
    if not raw:
        return 1
    try:
        return max(0, int(raw))
    except ValueError:
        return 1


def _nhl_live_full_generation_seconds() -> float:
    """`SYNDICATE_NHL_LIVE_FULL_GENERATION_SECONDS`, default 1800 (the NHL pregame
    sweep cadence); 0 restores a full generation on every live sweep."""
    raw = str(os.environ.get("SYNDICATE_NHL_LIVE_FULL_GENERATION_SECONDS") or "").strip()
    try:
        value = float(raw) if raw else 1800.0
    except ValueError:
        value = 1800.0
    return max(0.0, value)


def _nhl_live_generation_due(artifact_root: Path, date: str) -> bool:
    """True when a LIVE sweep should still run NHL's full owned generation.

    Due when the date's predictions are at least `_nhl_live_full_generation_seconds`
    old, or their age is unknown (missing, unreadable): an unknown age must never
    skip generation, or a slate could go a whole live window without predictions.
    """
    ceiling = _nhl_live_full_generation_seconds()
    if ceiling <= 0:
        return True
    if _odds_lane_step_deadline_enabled() and _nhl_live_generation_cooling_down(artifact_root, date, ceiling):
        return False
    path = artifact_root / "data" / "processed" / f"predictions_{date}.csv"
    try:
        age = time.time() - path.stat().st_mtime
    except Exception:
        return True
    return age >= ceiling


def _positive_seconds_env(name: str, default: float) -> float:
    """A positive number of seconds from env `name`; absent, unparseable or <= 0 = `default`."""
    raw = str(os.environ.get(name) or "").strip()
    try:
        value = float(raw) if raw else float(default)
    except ValueError:
        value = float(default)
    return value if value > 0 else float(default)


def _nhl_live_generation_deadline_seconds() -> float:
    """`SYNDICATE_NHL_LIVE_GENERATION_DEADLINE_SECONDS`, default 900: the live NHL
    generation step's own deadline (see `_NHL_LIVE_GENERATION_DEADLINE_DEFAULT_SECONDS`)."""
    return _positive_seconds_env("SYNDICATE_NHL_LIVE_GENERATION_DEADLINE_SECONDS", _NHL_LIVE_GENERATION_DEADLINE_DEFAULT_SECONDS)


def _nhl_pregame_generation_deadline_seconds() -> float:
    """`SYNDICATE_NHL_PREGAME_GENERATION_DEADLINE_SECONDS`, default 900: the pregame NHL
    generation step's own deadline (see `_NHL_PREGAME_GENERATION_SPLIT_ENV`)."""
    return _positive_seconds_env(_NHL_PREGAME_GENERATION_DEADLINE_ENV, _NHL_PREGAME_GENERATION_DEADLINE_DEFAULT_SECONDS)


def _nhl_pregame_generation_split_enabled() -> bool:
    """`SYNDICATE_NHL_PREGAME_GENERATION_SPLIT`: absent = ON; off / 0 / false / no = the
    inline full step. Needs `SYNDICATE_ODDS_LANE_STEP_DEADLINE` on as well."""
    if not _odds_lane_step_deadline_enabled():
        return False
    raw = str(os.environ.get(_NHL_PREGAME_GENERATION_SPLIT_ENV) or "").strip().lower()
    return raw not in {"0", "off", "false", "no"}


def _nhl_live_generation_timeout_marker(artifact_root: Path, date: str) -> Path:
    """The date's generation-timeout marker. ONE marker for both phases: it says "the NHL
    stats API just stalled a generation for this date", which a live and a pregame sweep
    share, so a timeout in either phase cools generation down in both."""
    return artifact_root / "data" / "processed" / f".nhl_live_generation_timeout_{date}.json"


def _nhl_live_generation_cooling_down(artifact_root: Path, date: str, ceiling: float, *, phase: str = "live") -> bool:
    """True for `ceiling` seconds after the date's NHL generation hit its deadline.

    WHY. A generation that times out writes no predictions, so their age stays over the
    cadence and EVERY following live sweep was due again: 11-18 01:21Z, 01:54Z and
    02:25Z each spent 1,800 s on the same stalled NHL stats API. The cooldown spaces
    retries at the generation cadence; the sweeps in between refresh NHL odds (fast).
    The log token names the phase that skipped: `NHL_LIVE_GENERATION_COOLDOWN` or
    `NHL_PREGAME_GENERATION_COOLDOWN`.
    """
    path = _nhl_live_generation_timeout_marker(artifact_root, date)
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return False
    if age < ceiling:
        print(
            f"[refresh_odds_sources] NHL_{str(phase).upper()}_GENERATION_COOLDOWN date={date} "
            f"since_timeout_seconds={int(age)} cooldown_seconds={int(ceiling)}",
            flush=True,
        )
        return True
    return False


def _nhl_pregame_generation_cooling_down(artifact_root: Path, date: str) -> bool:
    """A pregame sweep skips generation for one cadence (`_nhl_live_full_generation_seconds`,
    default 1,800 s; 0 = never) after the date's generation timed out in either phase."""
    ceiling = _nhl_live_full_generation_seconds()
    if ceiling <= 0:
        return False
    return _nhl_live_generation_cooling_down(artifact_root, date, ceiling, phase="pregame")


def _build_nhl_steps(args: argparse.Namespace) -> list[RefreshStep]:
    """NHL's refresh step -- FAST in a live sweep unless its generation is due.

    LANE `nhl-live-sweep-fast` (2026-10-03). `refresh_nhl_oddsapi.py` defaults to
    `--mode full`: odds collection PLUS the owned generation for the date and the
    look-ahead day (lineups, predictions, recommendations, a 1,000-sim props run).
    Nothing passed `--mode`, so EVERY live sweep paid for it. Measured on the fleet
    10-02/03: across the 8 slowest full live sweeps (823-1,506 s), this one step was
    6,291 of ~7,000 step-seconds (663-1,168 s each) while every other step took
    seconds -- and the sweep holds the single refresh lane, so 129 of 304 launches
    overnight were refused `lane_busy`.

    In a LIVE sweep the step now passes `--mode fast` (odds only; the existing
    predictions are left in place) unless the date's predictions are older than the
    pregame cadence, so a staggered slate's later games still get lineup/goalie-driven
    regeneration at most every ~30 min while an early game is live. Pregame and
    combined ("all") sweeps are unchanged.

    LANE `odds-lane-sport-deadline` (2026-11-17). When a live sweep's generation IS due
    and the switch is on, the one full step is split in two: the odds step runs
    `--mode fast` in NHL's normal turn, and a `--mode generate` step (no odds
    collection, so no extra OddsAPI calls) runs after every other sport, under its own
    deadline. A deadline hit writes a cooldown marker so the next sweeps do not retry
    a stalled generation every time.

    PREGAME (2026-11-18, same lane, `SYNDICATE_NHL_PREGAME_GENERATION_SPLIT`, absent =
    on). A pregame sweep is split the same way on every sweep (pregame always
    generates): `--mode fast` in NHL's turn, then a deferred `nhl_pregame_generation`
    with its own 900 s deadline and the SAME per-date timeout marker. While that marker
    is fresh the pregame sweep runs NHL odds only. `--phase all` stays one full step.
    """
    python_exe = _venv_python(REPO_ROOT)
    artifact_root = _local_source_artifact_root("nhl")
    base_command = [
        python_exe,
        "scripts/refresh_nhl_oddsapi.py",
        "--date",
        args.date,
        "--days-ahead",
        str(_nhl_days_ahead()),
        "--artifact-root",
        str(artifact_root),
    ]
    command = list(base_command)
    phase = str(getattr(args, "phase", "") or "").strip().lower()
    live = phase == "live"
    generation_due = live and _nhl_live_generation_due(artifact_root, str(args.date))
    live_fast = live and not generation_due
    split_generation = generation_due and _odds_lane_step_deadline_enabled()
    pregame_split = phase == "pregame" and _nhl_pregame_generation_split_enabled()
    pregame_cooling = pregame_split and _nhl_pregame_generation_cooling_down(artifact_root, str(args.date))
    if live_fast or split_generation or pregame_split:
        command += ["--mode", "fast"]
    steps = [
        RefreshStep(
            name="nhl_oddsapi_refresh",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=tuple(command),
            description=(
                "Refresh NHL team odds and player props lines into a Syndicate-owned artifact "
                "bundle, and build predictions for the slate date PLUS the next day so the cards "
                "board is not empty the evening before a slate."
                + (" LIVE FAST: odds only; generation not due." if live_fast else "")
                + (" LIVE FAST: odds only; generation runs as nhl_live_generation after every sport." if split_generation else "")
                + (" PREGAME FAST: odds only; generation cooling down after a timeout." if pregame_cooling else "")
                + (
                    " PREGAME FAST: odds only; generation runs as nhl_pregame_generation after every sport."
                    if pregame_split and not pregame_cooling
                    else ""
                )
            ),
        ),
    ]
    if pregame_split and not pregame_cooling:
        steps.append(
            RefreshStep(
                name="nhl_pregame_generation",
                phases=("pregame",),
                cwd=REPO_ROOT,
                command=tuple(base_command + ["--mode", "generate"]),
                description=(
                    "NHL owned generation (lineups, predictions, recommendations, props) for the slate "
                    "date plus the look-ahead day, without odds collection; deferred past every sport's "
                    "pregame odds and bounded by its own deadline."
                ),
                modes=("full",),
                timeout_seconds=_nhl_pregame_generation_deadline_seconds(),
                timeout_marker=str(_nhl_live_generation_timeout_marker(artifact_root, str(args.date))),
                deferred=True,
            )
        )
    if split_generation:
        steps.append(
            RefreshStep(
                name="nhl_live_generation",
                phases=("live",),
                cwd=REPO_ROOT,
                command=tuple(base_command + ["--mode", "generate"]),
                description=(
                    "NHL owned generation (lineups, predictions, recommendations, props) for the slate "
                    "date plus the look-ahead day, without odds collection; deferred past every sport's "
                    "odds and bounded by its own deadline."
                ),
                modes=("full",),
                timeout_seconds=_nhl_live_generation_deadline_seconds(),
                timeout_marker=str(_nhl_live_generation_timeout_marker(artifact_root, str(args.date))),
                deferred=True,
            )
        )
    return steps


def _build_nfl_steps(args: argparse.Namespace) -> list[RefreshStep]:
    python_exe = _venv_python(REPO_ROOT)
    artifact_root = _local_source_artifact_root("nfl")
    source_root = _source_repo_root("nfl", "NFL-Betting")
    season, week = _infer_nfl_context(source_root, artifact_root, args.season, args.week)
    steps = [
        # `schedule_{season}.csv` FIRST, because it is now a MODEL INPUT and not
        # just a calendar: syndicate/features/nfl/game_context.py reads its
        # `spread_line`/`total_line` to build the implied team total the prop
        # model's game-context adjustment runs on (+1.18 ROI points, measured
        # paired on 16,906 held-out 2025 bets).
        #
        # IT HAD NO AUTOMATED CALLER AT ALL before this -- `fetch_nfl_schedule.py`
        # was referenced only by its own docstring, a sibling's comment, and a
        # test. So the file existed on a developer machine and was never
        # refreshed or published anywhere, which made the whole mechanism inert
        # in production however correctly it was wired. Three separate things
        # were needed and all three were missing: an allowlist entry, a publish
        # call, and THIS -- something that actually runs it.
        #
        # Every cycle rather than once a season: books move spreads and totals
        # continuously, and a stale line is a wrong implied total, not a missing
        # one -- which is the failure mode that stays invisible. The fetch is one
        # small GitHub download.
        RefreshStep(
            name="nfl_schedule_refresh",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=(
                python_exe,
                "scripts/fetch_nfl_schedule.py",
                "--season",
                str(season),
            ),
            description="Refresh the NFL schedule (spread_line/total_line) and publish it to web.",
        ),
        RefreshStep(
            name="nfl_oddsapi_refresh",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=(
                python_exe,
                "scripts/refresh_nfl_oddsapi.py",
                "--artifact-root",
                str(artifact_root),
                "--season",
                str(season),
                "--week",
                str(week),
                # THE MODE WAS NEVER PASSED THROUGH, so `--mode fast` skipped
                # NCAAF's props and ran NFL's anyway. `refresh_nfl_oddsapi.py`
                # has implemented the split since it was written: `full` fetches
                # team odds THEN player props and materialises the artifact
                # bundle; `fast` runs team odds only. Team odds are the cheap
                # half and the one the board's in-play rows come from --
                # `fetch_nfl_team_odds_local` appends full-game AND segment rows
                # to the shared quote log (`_append_nfl_team_book_quotes`, on
                # `events + segment_payloads`), which is what `book_grid` reads.
                # Props are the platform's largest credit family (1,470,478 of
                # 5M this period), so a short in-play cadence is only affordable
                # with them left to the full sweep.
                #
                # NOT A BEHAVIOUR CHANGE FOR EXISTING SWEEPS: production runs
                # `SYNDICATE_LIVE_ODDS_REFRESH_MODE=full` on both workers, and
                # `full` is this argument's default on both sides.
                "--mode",
                str(getattr(args, "mode", "full") or "full").strip().lower() or "full",
            ),
            description="Refresh NFL team odds (fast) plus player props and the artifact bundle (full).",
        ),
    ]
    # Only shell fetch_nfl_preseason_odds.py while there's still an unplayed
    # preseason game on the real schedule for this season -- once every
    # preseason game has a final score, preseason_target_week() returns
    # None and there is nothing left for OddsAPI's preseason sport key
    # (americanfootball_nfl_preseason) to have a live line for.
    #
    # The schedule-status check is real-data-driven, but it is also the
    # ONLY gate -- if the preseason schedule mirror ever stopped being
    # refreshed with real final scores (a stalled fetch_nfl_preseason_
    # schedule.py run, say), it would read as "still unplayed" forever and
    # this step would keep firing indefinitely, well past the real
    # preseason window. Confirmed live: a stale/never-updated committed
    # schedule snapshot did exactly this in a regression test run against
    # date=2026-10-01 (October), long after preseason genuinely ends.
    # A real calendar backstop -- the actual 2026 preseason window is
    # Aug 7 - Sep 8 -- closes that gap without weakening the schedule
    # check for the real active window.
    requested_month = 0
    try:
        requested_month = int(str(args.date or "")[5:7])
    except (TypeError, ValueError):
        pass
    preseason_calendar_window = requested_month in (7, 8, 9)
    if preseason_calendar_window and nfl_preseason_target_week(season) is not None:
        steps.append(
            RefreshStep(
                name="nfl_preseason_oddsapi_refresh",
                phases=("pregame", "live"),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/fetch_nfl_preseason_odds.py",
                    "--season",
                    str(season),
                ),
                description="Refresh NFL preseason market odds into a Syndicate-owned artifact bundle.",
            )
        )
    return steps


def _college_raw_outputs_root(slug: str, date_str: str) -> Path:
    """Where a college odds step writes its CSVs: the bundle the post-refresh tracking reads.

    This was `REPO_ROOT/data/<slug>_source`, the checkout, while `_post_refresh_root` reads the data
    root. On the fleet the two differ, so every college tracking sync found no file and reported
    `empty_snapshot` / `no_odds_snapshots` (all runs on 2026-11-04). The one other reader,
    `ncaab.live_resim.odds_team_names`, already searches the data root first."""
    return _local_source_bundle_root(slug) / "raw_outputs" / "by_date" / date_str


def _build_ncaab_steps(args: argparse.Namespace) -> list[RefreshStep]:
    python_exe = _venv_python(REPO_ROOT)
    raw_outputs_root = _college_raw_outputs_root("ncaab", args.date)
    markets = _effective_markets("ncaab", args.markets)
    return [
        RefreshStep(
            name="ncaab_odds_history_snapshot",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=(
                python_exe,
                "scripts/refresh_ncaab_odds_history.py",
                "--date",
                args.date,
                "--region",
                args.regions,
                "--out-dir",
                str(raw_outputs_root),
                "--mode",
                "current",
                "--markets",
                markets,
            ),
            description="Refresh NCAAB current-day odds snapshot with full-game and derivative markets.",
        )
    ]


def _build_wncaab_steps(args: argparse.Namespace) -> list[RefreshStep]:
    """Women's college basketball (lane wncaab-module, 2026-11-02): NCAAB's runner with `--league wncaab`
    -- OddsAPI `basketball_wncaab`, quarter + half segments, its own raw outputs and quote log."""
    python_exe = _venv_python(REPO_ROOT)
    raw_outputs_root = _college_raw_outputs_root("wncaab", args.date)
    markets = _effective_markets("wncaab", args.markets)
    return [
        RefreshStep(
            name="wncaab_odds_snapshot",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=(
                python_exe,
                "scripts/refresh_ncaab_odds_history.py",
                "--league",
                "wncaab",
                "--date",
                args.date,
                "--region",
                args.regions,
                "--out-dir",
                str(raw_outputs_root),
                "--mode",
                "current",
                "--markets",
                markets,
            ),
            description="Refresh WNCAAB current-day odds: full-game for every game, quarter/half lines while open.",
        )
    ]


def _infer_ncaaf_context(season: int | None, week: int | None) -> tuple[int, int]:
    """(season, week) for the week-keyed NCAAF props capture.

    Explicit args win. Otherwise `ncaaf_target_week` is the same resolver the
    board uses, so the capture and the reader agree on which week they are
    talking about -- a capture filed under a week the card never asks for is
    indistinguishable, from the board, from no capture at all.

    Falls back to the calendar year and week 1 rather than raising: this runs
    inside a sweep that must not be taken down by a props-side lookup, and an
    over-eager week 1 capture is a wasted call, not a wrong number.
    """
    from syndicate.features.shared.football_season import football_season

    resolved_season = int(season) if season else football_season()
    if week:
        return resolved_season, int(week)
    try:
        from syndicate.features.ncaaf.sources import ncaaf_target_week

        return resolved_season, int(ncaaf_target_week(resolved_season) or 1)
    except Exception:
        return resolved_season, 1


def _build_ncaaf_steps(args: argparse.Namespace) -> list[RefreshStep]:
    python_exe = _venv_python(REPO_ROOT)
    artifact_root = _local_source_artifact_root("ncaaf")
    # Props are week-keyed and land under the source BUNDLE root, not the
    # artifact root -- `_local_source_artifact_root` appends `source_artifacts`
    # locally and does not on Render, so it names two different layouts and is
    # the wrong helper for a path that has to be identical in both.
    ncaaf_season, ncaaf_week = _infer_ncaaf_context(args.season, args.week)
    props_out = (
        _local_source_bundle_root("ncaaf")
        / "data"
        / "processed"
        / f"oddsapi_player_props_{int(ncaaf_season)}_wk{int(ncaaf_week)}.csv"
    )
    command = [
        python_exe,
        "scripts/refresh_ncaaf_oddsapi.py",
        "--artifact-root",
        str(artifact_root),
    ]
    if args.week is not None:
        command.extend(["--week", str(args.week)])
    return [
        # THE BOARD'S LIVE STATE, AND IT IS FIRST BECAUSE IT IS CHEAP AND
        # FRESHNESS IS THE WHOLE POINT.
        #
        # WHAT THIS REPLACES. `ncaaf/cards.py:_attach_live_state` used to fetch
        # ESPN's scoreboard (1,441,192 B uncompressed) from inside the WEB
        # REQUEST PATH, behind a 45 s cache that is PER PROCESS -- and
        # `WEB_CONCURRENCY = 2`, so every fetch happened twice. `CLAUDE.md`'s
        # load-bearing rule is that workers fetch and web reads; the repo's own
        # guard had been reporting the violation all along, at 205
        # `request_path_guard: compute in request path` warnings per 1,200 log
        # lines. This step is the producer that lets web read instead.
        #
        # `live_game_state.ncaaf_game_state_index` reads the record this
        # writes and falls back to fetching when it is absent or older than
        # `SYNDICATE_NCAAF_LIVE_STATE_MAX_AGE_SECONDS` (240 s). So if this step
        # stops running, the board does not break -- it silently reverts to the
        # old behaviour, which is why that function also reports `source=` and
        # why `NCAAF_LIVE_STATE` now carries `source=worker=N,fetch=N`.
        #
        # FIRST IN THE LIST, for the reason the soccer live-state block below
        # states in its own words: a cheap step queued behind expensive ones
        # can go stale exactly when games are running. The staleness bound is
        # 240 s against a live-phase inter-run gap measured at median 60 s and
        # max 321 s (2026-09-06), so a step that slips behind the expensive
        # captures would spend the slate falling back to a web fetch.
        #
        # NOT SEPARATELY GATED, ON PURPOSE, and this file already says why: the
        # `#520` note below records that re-applying an upstream gate at the
        # launch site is exactly how NFL lost 24 hours of capture. An empty
        # scoreboard is one cheap GET (~107 KB gzipped, since the outbound
        # `Accept-Encoding` change) and writes a record with no games, which is
        # the correct reading for a quiet day.
        RefreshStep(
            name="ncaaf_live_state",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            # `--season/--week` makes the producer cover EVERY past-or-current
            # kickoff date in the week, which is exactly the set the board asks
            # for. Measured in production 2026-09-06 before this existed: the
            # board requested 6 dates (`source=fetch=6`), so a `--date`-only
            # producer would have covered ONE of six and left web fetching the
            # rest -- while looking correct to any check that only reads today.
            command=(
                python_exe, "scripts/poll_ncaaf_live_state.py",
                "--date", args.date,
                "--season", str(int(ncaaf_season)), "--week", str(int(ncaaf_week)),
            ),
            description="Capture NCAAF live game state so the board READS it instead of fetching ESPN in the request path.",
        ),
        # `#552`. THE MARKET CAPTURE GOES FIRST, and it is the step that gives
        # the NCAAF board a price at all.
        #
        # Until this existed the board had a projection on all 51 week-1 games
        # and a line on none: `ncaaf/cards.py` read its lines from
        # `cfbd_lines_{season}_wk{week}.json`, whose only two writers
        # (`fetch_ncaaf_market_lines.py`, `fetch_cfbd_lines.py`) have ZERO
        # callers on any service and which exists in git at no SHA. The step
        # below refreshes the LEGACY recommendation bundle and never wrote a
        # book line.
        #
        # NO --season/--week ON PURPOSE. The fetch takes whatever OddsAPI is
        # quoting and shards each event by its OWN commence date, because NCAAF
        # weeks are not calendar windows -- 2026 week 1 spans 08-29 to 09-07, so
        # a week-keyed capture would file ten days of games under one key and
        # the board (which reads per kickoff date) would find none of them.
        #
        # ORDER MATTERS ONLY ONE WAY: if the legacy bundle step below fails, the
        # book lines are already captured. The reverse is not true, and the
        # lines are the load-bearing half.
        #
        # RUNNING THIS OUT OF SEASON IS SAFE AND NOT SEPARATELY GATED. An empty
        # OddsAPI response costs one credit and appends nothing. A second gate
        # here would double-gate the sport against
        # `live_refresh_loop._weekly_sport_claimed_by_fast_tick`, which already
        # decides whether NCAAF belongs on this sweep at all -- and `#520`
        # records that re-applying an upstream gate at the launch site is
        # exactly how NFL lost 24 hours of capture.
        #
        # The fetcher prints its team-name resolution report on every run, so
        # `UNRESOLVED_TEAMS` lands in the sweep log without a separate pass.
        # That matters: an unresolved school is a game that silently shows no
        # line, and the board cannot tell that apart from "no book quoted it".
        RefreshStep(
            name="ncaaf_game_lines_oddsapi",
            phases=("pregame", "live"),
            cwd=REPO_ROOT,
            command=(python_exe, "scripts/fetch_ncaaf_oddsapi_game_lines.py"),
            description="Capture NCAAF moneyline/spread/total from OddsAPI into the shared book-quote log.",
        ),
        # `#557`. PLAYER PROPS, AND THEY HANG OFF THE GAME-LINES STEP RATHER
        # THAN THE LEGACY BUNDLE BELOW -- which is a correction, not a
        # preference.
        #
        # The capture was first wired inside `refresh_ncaaf_oddsapi.py`, on the
        # reasoning that NFL's props hang off NFL's odds runner. That runner
        # CANNOT RUN FOR 2026 and never will: `_resolve_data_root` requires a
        # `college_football_schedule_<season>_predicted_totals_enhanced*.csv`,
        # git holds 359 of them and **every one is season 2025**, and even were
        # one found `_should_skip_auto_refresh` returns True the moment
        # `prediction_season < current year`. Measured on production
        # 2026-08-27T01:04:55Z, after the path fix that made its error legible:
        #
        #     STEP_FAIL name=ncaaf_lines_snapshot runtime_seconds=0 return_code=1
        #     FileNotFoundError: ... Searched: <root>/data, <root>,
        #       <root>/source_artifacts
        #
        # So props wired there were unreachable in exactly the season they were
        # built for. This step is independent of that one and of its data.
        #
        # WEEK-KEYED, unlike the game-lines step directly above, and the
        # asymmetry is deliberate. Game lines shard by each event's OWN
        # commence date because NCAAF weeks are not calendar windows. Props are
        # read back by `(season, week)` -- `ncaaf/props.py` indexes the CSV that
        # way and the card asks for `week=1` -- so the file has to be
        # week-keyed to be found at all.
        #
        # `data/processed/` IS LOAD-BEARING: the hot-artifact allowlist already
        # carries `*_source/data/processed/oddsapi_player_props_*.csv`, so the
        # capture crosses worker -> web with no allowlist change. One directory
        # shallower and it can never reach the board, and it fails as an empty
        # props panel rather than an error.
        #
        # LAST, because it is the expensive half: props are billed per event
        # per market, against one call for the lines. If the sweep is going to
        # run out of time or credits, it should lose props and keep prices.
        RefreshStep(
            name="ncaaf_player_props_oddsapi",
            phases=("pregame", "live"),
            # `ncaaf-live-cadence`, 2026-09-03. FULL ONLY, and this is the step
            # that made a short NCAAF cadence impossible.
            #
            # It is billed per EVENT per MARKET and issues one HTTP request per
            # (event, market) pair on the per-market fallback path -- ~130
            # events x 9 markets. Production 2026-09-03T22:50Z: ncaaf has made
            # **113,843 calls for 9,495 credits**, i.e. the calls are real and
            # the credits are only low because OddsAPI returns nothing for most
            # college events right now. That is a property of THIS week's
            # market, not a guarantee: once the books post college props the
            # same sweep costs ~1,170 credits, and at a 30-minute cadence that
            # alone is ~1.7M credits/month against a 5,000,000 cap.
            #
            # So the game lines -- ONE request, 9 credits -- are exempted from
            # it rather than the other way round. `mode="fast"` takes the price
            # and leaves the props; `mode="full"` (what both workers run today)
            # is unchanged.
            modes=("full",),
            cwd=REPO_ROOT,
            command=(
                python_exe,
                "scripts/fetch_ncaaf_oddsapi_props_local.py",
                "--season",
                str(ncaaf_season),
                "--week",
                str(ncaaf_week),
                "--out",
                str(props_out),
            ),
            description="Capture NCAAF player props from OddsAPI into the allowlisted week-keyed CSV.",
        ),
        RefreshStep(
            name="ncaaf_lines_snapshot",
            phases=("pregame", "live"),
            # FULL ONLY, same lane change as the props step above. This is the
            # LEGACY recommendation-bundle runner, and the comment on the props
            # step records that it CANNOT run for 2026 at all
            # (`_resolve_data_root` wants a 2025-only predicted-totals CSV;
            # measured `STEP_FAIL ... return_code=1` on production
            # 2026-08-27T01:04:55Z). Carrying a step that is known to fail into
            # a 5-minute autorun would mean every run reports `ok=false` and the
            # one signal that matters -- did the PRICE land -- would be buried
            # under a failure nobody is acting on.
            modes=("full",),
            cwd=REPO_ROOT,
            command=tuple(command),
            description="Refresh NCAAF lines and bundle source recommendation artifacts through a Syndicate-owned runner.",
        ),
    ]


_SOCCER_LEAGUE_SLUGS = (
    "epl",
    "la_liga",
    "bundesliga",
    "serie_a",
    "ligue_1",
    "mls",
    "eredivisie",
    "primeira_liga",
    "championship",
    "belgian_pro_league",
    # UEFA club competitions: schedule, game odds and live scoreboard state
    # only -- `_build_soccer_steps` gives them no ratings history, roster,
    # props, sim or picks step (`soccer.sources.UEFA_COMPETITIONS`).
    "ucl",
    "uel",
    "uecl",
)


# Matches Layer 2's own `horizon_days` default: the board ranks today and
# tomorrow, so simulating past that is work nothing can consume. Env-overridable
# for a backfill that legitimately wants the whole week.
def _soccer_sim_horizon_days() -> int:
    raw = str(os.environ.get("SYNDICATE_SOCCER_SIM_HORIZON_DAYS") or "").strip()
    try:
        return max(0, int(raw)) if raw else 1
    except ValueError:
        return 1


_SOCCER_SIM_HORIZON_DAYS = _soccer_sim_horizon_days()


# A FUTURE-DATED PREGAME RUN SIMULATES ITS OWN DATE, NOT THE WHOLE HORIZON
# `[2026-11-18, lane soccer-pregame-odds-lane]`. On the fleet the only such run is
# refresh-worker's look-ahead (`live_refresh_loop._launch_look_ahead_refresh`,
# `warm_next_day_slate`): 86 of 86 pregame runs dated after Central today, 0 of 170
# on every other lane, 11-13..11-18. It launches every sport for TOMORROW, hourly --
# but soccer's step is week-scoped from TODAY with refresh-worker's
# `SYNDICATE_SOCCER_SIM_HORIZON_DAYS=7`, a value set for the weekly autorun's unit
# list (`run_refresh_worker.py`), so each look-ahead re-simulated every fixture
# in the next 7 days. Measured: 16.0 s per match uncontended (1.6 + 16.04 x matches
# per league step, n=391); 50-62 matches per run by 11-16..11-18; run hold p50
# 1,201 s, max 3,035 s; 4.65 / 5.59 sim-hours a day on 11-16 / 11-17 -- 61% of
# refresh-worker's soccer sim time, re-writing the files the weekly autorun
# (every league-date, 4 h) already owns. It never held the LIVE odds lane (0 of
# 430 live-odds-worker lane_busy refusals 11-14..11-18 had a soccer-led holder):
# this is a refresh-worker CPU/lane cost, bounded here per sport.
#
# Anchored, the run takes the week of ITS date and `--horizon-days 0 --date
# <date>`: that date's fixtures only. A league with none exits 0 ("nothing to
# simulate") and writes nothing, so no empty artifact and no new date-index entry.
# Absent = ON; off / 0 / false / no = today's command exactly. Child script: a fleet
# fast-forward loads it, no role restart.
_SOCCER_LOOKAHEAD_DATE_ANCHOR_ENV = "SYNDICATE_SOCCER_LOOKAHEAD_DATE_ANCHOR"


def _soccer_lookahead_date_anchor_enabled() -> bool:
    raw = str(os.environ.get(_SOCCER_LOOKAHEAD_DATE_ANCHOR_ENV) or "").strip().lower()
    return raw not in {"0", "off", "false", "no"}


def _soccer_lookahead_anchor_date(args: argparse.Namespace) -> str:
    """The run's own date when it is a future-dated PREGAME run with no pinned
    `--soccer-date`, else "". "" means the unchanged week + horizon scope."""
    if not _soccer_lookahead_date_anchor_enabled():
        return ""
    if str(getattr(args, "phase", "") or "").strip().lower() != "pregame":
        return ""
    if str(getattr(args, "soccer_date", "") or "").strip():
        return ""
    run_date = str(getattr(args, "date", "") or "").strip()
    try:
        is_future = datetime.strptime(run_date, "%Y-%m-%d").date() > central_today()
    except ValueError:
        return ""
    return run_date if is_future else ""


def _soccer_artifact_scope_args(
    league: str, fallback_date: str, *, pinned_date: str = "", anchor_date: str = ""
) -> tuple[str, ...]:
    # PINNED DATE (#282). When the caller has already resolved a single
    # league-date -- which is what the per-league launcher in
    # run_refresh_worker.py does -- take it verbatim and skip the week
    # resolution below entirely. This is the "one league, one date" unit the
    # whole per-league split exists to produce, and resolving the week again
    # here would silently widen it back out to every in-horizon date in the
    # matchweek, which is exactly the regression 16c26e5f was fixing.
    if str(pinned_date or "").strip():
        return ("--date", str(pinned_date).strip())
    # Regenerating only args.date's fixtures meant a match several days out
    # in the currently-displayed week (soccer's cards are week-based nav,
    # not date-based) never got refreshed until "today" naturally caught up
    # to it -- confirmed 2026-07-21: today had no MLS games, so the routine
    # tick kept rewriting an empty artifact for today while the real
    # 07-22..07-25 slate everyone was looking at sat stale. Unlike MLB/NBA/etc,
    # which are refreshed per-day but re-run daily anyway, soccer's board is
    # scoped to a whole week at a time, so the refresh needs to cover the
    # whole week too. build_soccer_artifacts.py already supports this via
    # --week/--season (loops every date the schedule artifact lists for that
    # week); this just always uses it instead of a single --date.
    # HORIZON, added 2026-08-08. The week scope above is still right for
    # WHICH week; what it got wrong was simulating every date IN it. Measured
    # across the ten active leagues, one sweep was **26 league-dates and only
    # FOUR were today** -- la_liga's week 1 alone spans six dates Aug 15-21,
    # serie_a's four across Aug 22-28. At ~145s per league-date that is ~63
    # minutes of continuous sim per sweep, on 4h/8h intervals, for fixtures up
    # to twenty days out that no board can rank.
    #
    # Bounding to today+1 (Layer 2's own `horizon_days`) takes it to ~7
    # league-dates, ~17 minutes. Measured, not estimated. It matters because
    # this runs on refresh-worker, where the live-lens loop was concurrently
    # observed stretching a 60-second interval to 22 minutes.
    #
    # A league with nothing inside the horizon now writes nothing and exits 0
    # with a plain message -- deliberately NOT the `SystemExit` that made the
    # missing-schedule case invisible for two sessions.
    if str(anchor_date or "").strip():
        # See `_soccer_lookahead_anchor_date`: the week of the run's OWN date (so a
        # date in the next matchweek resolves), horizon 0 from that date.
        anchor = str(anchor_date).strip()
        try:
            season = soccer_default_season(league)
            week = soccer_default_week(league, season, reference_date=anchor)
            if soccer_week_date_list(league, season, week):
                return ("--week", str(week), "--season", str(season), "--horizon-days", "0", "--date", anchor)
        except Exception:
            pass
        return ("--date", fallback_date)
    try:
        season = soccer_default_season(league)
        week = soccer_default_week(league, season)
        if soccer_week_date_list(league, season, week):
            return ("--week", str(week), "--season", str(season), "--horizon-days", str(_SOCCER_SIM_HORIZON_DAYS))
    except Exception:
        pass
    # Fall back to single-date scope if the current week can't be resolved
    # (e.g. schedule artifact not fetched yet on a fresh disk) rather than
    # failing the step outright.
    return ("--date", fallback_date)


# `#357`. build_soccer_artifacts.py hard-requires a per-league ratings history and
# EXITS 1 when it is absent, but nothing in this orchestrator has ever created one
# -- `fetch_soccer_history_local.py` appeared nowhere in this file. A pipeline that
# requires an input no step produces cannot recover from ever losing it, and the
# loss is silent: the launcher is fire-and-forget and the subprocess's stderr goes
# to a file on the worker's disk that web structurally cannot read.
#
# Three strategies, because `_load_team_ratings` has three branches and only the
# middle one matches the error message most people would grep for:
#
#   mls                                    live ASA fetch, needs nothing on disk
#   eredivisie/primeira_liga/championship/  <league>/history/matches_*.csv
#     belgian_pro_league                        -> --kind matches
#   epl/la_liga/bundesliga/serie_a/ligue_1  <league>/team_history/teams_*.csv
#                                             -> --kind teams (Understat-only)
#: UEFA props window (hours before kickoff). Books post soccer props in the last day or so.
_SOCCER_UEFA_PROPS_HORIZON_HOURS = 24
#: UEFA GAME-markets window (btts, corners), wider than the props one (lane uefa-corners-window, 2026-11-04): 72h
#: covers the board's TODAY and TOMORROW tabs from any hour. Past 24h each event costs a game-markets-only call
#: (<= 2 credits, one per market returned; probe x-requests-last 2), and OddsAPI lists one matchday at a time.
_SOCCER_UEFA_GAME_MARKETS_HORIZON_HOURS = 72

_SOCCER_GOALS_BASED_RATING_LEAGUES = {"eredivisie", "primeira_liga", "championship", "belgian_pro_league"}
_SOCCER_HISTORY_SEASON_DEPTH = {"matches": 3, "teams": 2}


def _soccer_history_step(league: str, soccer_root: Path, python_exe: str) -> RefreshStep | None:
    """Fetch this league's ratings history, but ONLY when it is missing.

    Returns None when the files are already there, so this is not a per-tick
    network fetch and is a strict no-op on a healthy disk -- the bootstrap sync
    seeds `data/soccer_source` from the repo on every service start, so in the
    normal case this step never materialises at all.

    That "no-op when healthy" property is deliberate and worth stating: it means
    shipping this CANNOT be confirmed by watching production go green. If the
    disk already has history, nothing changes and the real failure is elsewhere.
    The step is here so the pipeline can heal a genuinely bare disk, not as
    evidence about what today's failure was.
    """
    if league == "mls":
        return None
    if league in _SOCCER_GOALS_BASED_RATING_LEAGUES:
        kind, subdir, pattern = "matches", "history", "matches_*.csv"
    else:
        kind, subdir, pattern = "teams", "team_history", "teams_*.csv"
    target_dir = soccer_root / league / subdir
    try:
        if any(target_dir.glob(pattern)):
            return None
    except Exception:
        # Unreadable is not empty. Refetching over a directory we merely failed to
        # stat would turn a transient IO error into a network call every tick.
        return None
    try:
        season = int(soccer_default_season(league))
    except Exception:
        return None
    # Completed seasons only: the current one is partial (or, in August, empty),
    # and Understat/football-data publish it as it goes. Matches the season set
    # already committed under data/soccer_source.
    depth = _SOCCER_HISTORY_SEASON_DEPTH[kind]
    seasons = ",".join(str(season - offset) for offset in range(depth, 0, -1))
    print(
        f"SOCCER_HISTORY_MISSING league={league} kind={kind} dir={target_dir} "
        f"seasons={seasons} (adding a fetch step; the sim would otherwise exit 1)",
        file=sys.stderr,
        flush=True,
    )
    return RefreshStep(
        name=f"soccer_{league}_history",
        # Both phases, and FIRST in the step list: the autorun launches with
        # --phase live, under which only `_artifacts` and `_live_state` run. A
        # pregame-only prerequisite would never execute on the path that needs it.
        phases=("pregame", "live"),
        # Full refreshes only (lane `soccer-live-lane-priority`, 2026-10-10): the soccer-live fast
        # autorun must carry only the in-play captures. Fleet sweeps run mode=full, so unchanged.
        modes=("full",),
        cwd=REPO_ROOT,
        command=(
            python_exe,
            "scripts/fetch_soccer_history_local.py",
            "--league",
            league,
            "--kind",
            kind,
            "--seasons",
            seasons,
            # Explicit: the fetcher defaults --out-dir to the REPO tree, which on
            # Render is not the root the sim reads.
            "--out-dir",
            str(target_dir),
        ),
        description=f"Seed {league}'s {kind} history so the sim has ratings input.",
    )



#: The four leagues served by ESPN match-summary aggregation, not Understat/ASA.
#:
#: THEY WERE EXCLUDED, AND THAT LEFT THEM ON THE COMPLETED 2025-26 FILE. The
#: exclusion dated from when `fetch_players` raised SystemExit for them without
#: `--espn-date-windows`; lane `soccer-espn-player-leagues` made it derive the
#: windows (`season_date_windows`) and never came back to this list. Measured
#: 2026-09-15 (`.syndicate/findings_2026-09-15_soccer_season_market_audit.md`,
#: lane `soccer-player-substrate`): real shots attributable to a listed player
#: were 36% championship / 53% primeira_liga / 56% belgian_pro_league / 62%
#: eredivisie, the four worst of ten. Every promoted club -- Bolton, Cardiff,
#: Lincoln, Cambuur, Willem II, ADO, Maritimo, Viseu -- and every club relegated
#: from another league published with ZERO players, because no file on disk had
#: ever seen them.
_SOCCER_ESPN_PLAYER_LEAGUES = frozenset({
    "eredivisie", "primeira_liga", "championship", "belgian_pro_league",
})

#: Leagues whose CURRENT-season player rates the weekly producer refreshes:
#: MLS via ASA, the five Understat leagues, and the four ESPN leagues above.
_SOCCER_PLAYER_FETCH_LEAGUES = frozenset({
    "mls", "epl", "la_liga", "bundesliga", "serie_a", "ligue_1",
}) | _SOCCER_ESPN_PLAYER_LEAGUES

#: How stale a CURRENT-season roster may be before it is refetched. DAILY.
#:
#: It was weekly, on the argument that the file only changes when a match is
#: played -- which is exactly why weekly was too slow. Measured 2026-09-15 over
#: the big five and MLS: shots by a player the sim DID list for that club on some
#: date, but not on the date he shot, were overwhelmingly "listed on a LATER date
#: only" -- EPL 66 of 100 shots, La Liga 133/154, Serie A 120/129, Ligue 1
#: 130/141, MLS 343/343. That is the new signing who starts and shoots while the
#: file still predates his debut. The file still changes at most once a day, so
#: mid-slate churn stays bounded. Cost: one GET per Understat/ASA league, and one
#: season of ESPN summaries per ESPN league (9-13 s each, measured 2026-09-04).
_SOCCER_PLAYER_REFRESH_DAYS = 1.0

#: Days into its season before an ESPN league's producer may run.
#:
#: ESPN rows need `min_appearances` (3) before a player is emitted, so an ESPN
#: league's current-season aggregation is EMPTY for about its first three
#: matchweeks, and `_write_csv` refuses to publish an empty file (correctly: an
#: empty frame would overwrite a good one). Without this gate the step would FAIL
#: on every tick of every August. Understat and ASA emit rows from the first
#: minute (floor 1, shrunk toward a prior), so they are not gated.
_SOCCER_PLAYER_ESPN_MIN_SEASON_DAYS = 21


def _soccer_schedule_full_rebuild_seconds() -> float:
    """How old the last FULL-season schedule build may get before the next run
    rebuilds it. `SYNDICATE_SOCCER_SCHEDULE_FULL_REBUILD_SECONDS`, default 6h;
    0 restores a full build on every run.
    """
    raw = str(os.environ.get("SYNDICATE_SOCCER_SCHEDULE_FULL_REBUILD_SECONDS") or "").strip()
    try:
        value = float(raw) if raw else 21600.0
    except ValueError:
        value = 21600.0
    return max(0.0, value)


def _soccer_schedule_full_age_seconds(league: str, soccer_root: Path) -> float | None:
    """Seconds since this league's last FULL schedule build; None when unknown."""
    try:
        season = int(soccer_default_season(league))
        path = soccer_root / league / "api" / "schedule" / f"schedule_{season}.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        stamp = payload.get("full_generated_at") if isinstance(payload, dict) else None
        if not stamp:
            # Written before near mode existed: every build then was full.
            stamp = payload.get("generated_at") if isinstance(payload, dict) else None
        built = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        if built.tzinfo is None:
            built = built.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - built).total_seconds()
    except Exception:
        return None


def _soccer_schedule_full_rebuilds_per_run() -> int:
    """`SYNDICATE_SOCCER_SCHEDULE_FULL_REBUILDS_PER_RUN`, default 1 (0 = no limit)."""
    raw = str(os.environ.get("SYNDICATE_SOCCER_SCHEDULE_FULL_REBUILDS_PER_RUN") or "").strip()
    try:
        value = int(raw) if raw else 1
    except ValueError:
        value = 1
    return max(0, value)


def _soccer_schedule_full_rebuild_leagues(leagues: list[str], soccer_root: Path) -> set[str]:
    """The leagues allowed a FULL schedule rebuild this run: the stalest due ones, capped.

    WHY A CAP (lane `layer2-freshness-1h`, 2026-10-03). The near window cut a soccer
    run from ~24 min to 5.0, but every league's last full build landed within ~35 min
    of the others (23:40-00:16Z), so all ten would come due together every 6h and
    rebuild in ONE ~20-min run -- holding the refresh lane the live sweeps share
    (the last such run, 2026-10-02 23:38-00:32Z, refused ~22 sweeps incl. LIVE
    nhl/nfl/ncaaf). One full rebuild per run (1-4 min each) spreads them out; the
    rest stay near until their turn. Cost: with ten leagues and a 45-min run cadence
    a league's full rebuild can lag to ~10 runs (~7.5h) instead of 6h.

    Unknown age counts as the stalest. 0 for the per-run limit, or a 0 rebuild
    interval, allows every due league (the previous behaviour).
    """
    ceiling = _soccer_schedule_full_rebuild_seconds()
    if ceiling <= 0:
        return set(leagues)
    due: list[tuple[float, str]] = []
    for league in leagues:
        age = _soccer_schedule_full_age_seconds(league, soccer_root)
        if age is None or age >= ceiling:
            due.append((float("inf") if age is None else age, league))
    due.sort(reverse=True)
    limit = _soccer_schedule_full_rebuilds_per_run()
    chosen = due if limit <= 0 else due[:limit]
    return {league for _, league in chosen}


def _soccer_schedule_step(
    league: str, soccer_root: Path, python_exe: str, *, allow_full: bool = True
) -> RefreshStep:
    """FULL season while the last full build is stale or unknown, else `--near`.

    Lane `layer2-freshness-1h`, 2026-10-02: schedule steps were 1,327 of a soccer
    pregame run's 1,416 seconds (every league's full season, ~15 ESPN windows
    each, on every run) against 11s of odds -- see `build_soccer_schedule.py`.
    The near window refetches what a match day changes (status, scores) in one
    window; a full rebuild still runs every `_soccer_schedule_full_rebuild_seconds`.
    Unknown age (no file, unreadable, unparseable stamp) is a FULL build: never
    let an unreadable file stretch the gap between full rebuilds.
    """
    command = [python_exe, "scripts/build_soccer_schedule.py", "--league", league, "--out-root", str(soccer_root)]
    ceiling = _soccer_schedule_full_rebuild_seconds()
    age = _soccer_schedule_full_age_seconds(league, soccer_root) if ceiling > 0 else None
    # Not this league's turn for a full rebuild (`_soccer_schedule_full_rebuild_leagues`):
    # near even when stale. A league with no usable file still gets a full build --
    # `build_schedule_near` falls back to one by itself.
    near = (age is not None and age < ceiling) or not allow_full
    if near:
        command.append("--near")
    return RefreshStep(
        name=f"soccer_{league}_schedule",
        phases=("pregame",),
        cwd=REPO_ROOT,
        command=tuple(command),
        description=(
            f"Refresh {league} ESPN schedule/fixture artifact "
            + ("(near window, merged)." if near else "(full season).")
        ),
    )


def _soccer_players_step(league: str, soccer_root: Path, python_exe: str) -> RefreshStep | None:
    """Refetch this league's CURRENT-season player rates once they go stale.

    A SIBLING OF `_soccer_history_step`, DELIBERATELY NOT A BRANCH INSIDE IT.
    That function returns None for MLS and fetches only when files are MISSING.
    Both are right for a completed-season ratings file and wrong here: a
    current-season roster starts nearly empty and fills week by week, so
    "already present" is not "already correct".

    WHY THIS EXISTS. The player CSVs had no producer at all -- every roster on
    disk is a hand-run, git-committed seed, and the newest European file is
    `players_2025.csv`, i.e. the COMPLETED 2025-26 season. Every summer-2026
    signing and both promoted clubs are therefore absent from the sim, which is
    a large share of the soccer prop rows that go unmatched because the sim
    never published that player for that match at all.

    GATED ON MTIME, not existence: absent or stale refetches, fresh is a no-op,
    so this is not a per-tick network call.
    """
    if league not in _SOCCER_PLAYER_FETCH_LEAGUES:
        return None
    try:
        season = int(soccer_default_season(league))
    except Exception:
        return None
    if league in _SOCCER_ESPN_PLAYER_LEAGUES:
        # UNKNOWN DECLINES. Declining costs one day of freshness; running
        # blind costs a failing step on every tick until the season fills.
        try:
            season_start, _season_end = soccer_season_date_range(league, season)
            elapsed_days = (central_today() - season_start).days
        except Exception:
            return None
        if elapsed_days < _SOCCER_PLAYER_ESPN_MIN_SEASON_DAYS:
            return None
    target_dir = soccer_root / league / "players"
    target = target_dir / f"players_{season}.csv"
    try:
        age_days = (time.time() - target.stat().st_mtime) / 86400.0
    except FileNotFoundError:
        age_days = None
    except Exception:
        # Unreadable is not stale. Refetching over a path we merely failed to
        # stat would turn a transient IO error into a weekly network call.
        return None
    if age_days is not None and age_days < _SOCCER_PLAYER_REFRESH_DAYS:
        return None
    print(
        f"SOCCER_PLAYERS_STALE league={league} season={season} file={target} "
        f"age_days={'absent' if age_days is None else round(age_days, 1)} "
        f"(refetching; the sim's squad would otherwise be last season's)",
        file=sys.stderr,
        flush=True,
    )
    return RefreshStep(
        name=f"soccer_{league}_players",
        # Both phases, matching the history step: the autorun launches with
        # --phase live, so a pregame-only prerequisite would never run there.
        phases=("pregame", "live"),
        # Full refreshes only (lane `soccer-live-lane-priority`, 2026-10-10): the soccer-live fast
        # autorun must carry only the in-play captures. Fleet sweeps run mode=full, so unchanged.
        modes=("full",),
        cwd=REPO_ROOT,
        command=(
            python_exe,
            "scripts/fetch_soccer_history_local.py",
            "--league",
            league,
            "--kind",
            "players",
            # CURRENT season only. Past seasons are already on disk and do not
            # change; refetching them would rewrite the very files the dedupe
            # reads to find each player's biggest sample.
            "--seasons",
            str(season),
            # Explicit: the fetcher defaults --out-dir to the REPO tree, which
            # on Render is not the root the sim reads.
            "--out-dir",
            str(target_dir),
        ),
        description=f"Refresh {league}'s current-season player rates for the prop sim.",
    )


#: Lane `soccer-roster-refresh` (2026-10-06). ON unless set to 0/false/off/no.
_SOCCER_ROSTER_REFRESH_ENV = "SYNDICATE_SOCCER_ROSTER_REFRESH"
#: Refetch a league's ESPN roster once it is older than this.
_SOCCER_ROSTER_REFRESH_DAYS = 7.0


#: How stale a UEFA competition's branding file may be before it is refetched. The field changes only at the
#: draw and at each knockout round, so weekly is enough; the fetch is ONE ESPN `/teams` call.
_SOCCER_UEFA_BRANDING_REFRESH_DAYS = 7.0


def _soccer_uefa_branding_step(league: str, soccer_root: Path, python_exe: str) -> RefreshStep | None:
    """Refetch a UEFA competition's team branding once it goes stale (lane soccer-uefa-followups).

    WHY ONLY UEFA. The UEFA branding feeds `team_aliases._soccer_alias_to_name` (club NAMES only), which is
    what lets Kalshi/OddsAPI UEFA club spellings resolve, and a competition's field changes at the
    knockouts. Domestic branding has never had a producer and is not touched here.

    Gated on MTIME like `_soccer_rosters_step`: fresh is a no-op, absent or stale refetches. `--out-root`
    is explicit for the same reason the roster step's is: env-based resolution can land in the repo tree.
    """
    if soccer_league_has_sim(league):
        return None
    target = (soccer_root / league / "source_artifacts" / "data" / "processed" / "team_branding"
              / f"{league}_team_branding.csv")
    try:
        age_days = (time.time() - target.stat().st_mtime) / 86400.0
    except FileNotFoundError:
        age_days = None
    except Exception:
        return None  # unreadable is not stale
    if age_days is not None and age_days < _SOCCER_UEFA_BRANDING_REFRESH_DAYS:
        return None
    print(
        f"SOCCER_UEFA_BRANDING_STALE league={league} file={target} "
        f"age_days={'absent' if age_days is None else round(age_days, 1)}",
        file=sys.stderr,
        flush=True,
    )
    return RefreshStep(
        name=f"soccer_{league}_branding",
        phases=("pregame",),
        modes=("full",),
        cwd=REPO_ROOT,
        command=(
            python_exe,
            "scripts/build_team_branding_snapshot.py",
            "--sport",
            league,
            "--out-root",
            str(soccer_root),
        ),
        description=f"Refresh {league}'s ESPN team branding (UEFA club names for the Kalshi/OddsAPI joins).",
    )


def _soccer_rosters_step(league: str, soccer_root: Path, python_exe: str) -> RefreshStep | None:
    """Refetch this league's ESPN squad roster once it goes stale.

    THE GAP. `rosters_<season>.csv` had no producer: `build_soccer_rosters.py` was
    run by hand, and measured 2026-10-06 the fleet's files were the 2026-07-20 git
    seed (bundesliga 142 rows, ligue_1 223, la_liga 353 -- ESPN still filling 2026-27
    squads in July), with no serie_a growth since. The departed-player rescue in
    `build_soccer_artifacts._drop_departed_players` and the team roster pages both
    read this file, so both were reading a pre-season squad list.

    Same shape as `_soccer_players_step`: gated on MTIME, so a fresh file is a
    no-op and this is not a per-tick network call (~20 ESPN requests per league per
    refresh). `build_soccer_rosters.py` never lets a sparse fetch shrink a club.
    """
    if str(os.environ.get(_SOCCER_ROSTER_REFRESH_ENV) or "").strip().lower() in {"0", "false", "off", "no"}:
        return None
    try:
        season = int(soccer_default_season(league))
    except Exception:
        return None
    target = soccer_root / league / "api" / "rosters" / f"rosters_{season}.csv"
    try:
        age_days = (time.time() - target.stat().st_mtime) / 86400.0
    except FileNotFoundError:
        age_days = None
    except Exception:
        # Unreadable is not stale.
        return None
    if age_days is not None and age_days < _SOCCER_ROSTER_REFRESH_DAYS:
        return None
    print(
        f"SOCCER_ROSTERS_STALE league={league} season={season} file={target} "
        f"age_days={'absent' if age_days is None else round(age_days, 1)}",
        file=sys.stderr,
        flush=True,
    )
    return RefreshStep(
        name=f"soccer_{league}_rosters",
        # Both phases, matching the players step: the autorun launches with --phase live.
        phases=("pregame", "live"),
        # Full refreshes only (lane `soccer-live-lane-priority`, 2026-10-10): the soccer-live fast
        # autorun must carry only the in-play captures. Fleet sweeps run mode=full, so unchanged.
        modes=("full",),
        cwd=REPO_ROOT,
        command=(
            python_exe,
            "scripts/build_soccer_rosters.py",
            "--league",
            league,
            "--season",
            str(season),
            # Explicit: the builder defaults --out-root to the REPO tree, which is not
            # the root the sim reads.
            "--out-root",
            str(soccer_root),
        ),
        description=f"Refresh {league}'s ESPN squad roster (departed-player rescue, roster pages).",
    )


#: Lane `soccer-team-history-current-season` (2026-10-06). OFF unless set to 1/true/on: absent is OFF.
_SOCCER_CURRENT_HISTORY_ENV = "SYNDICATE_SOCCER_CURRENT_HISTORY"
#: Refetch the current-season ratings history once a day, like the player rates.
_SOCCER_CURRENT_HISTORY_REFRESH_DAYS = 1.0
#: Days into a season before the first fetch. The fetcher refuses to write an empty
#: file, so a fetch before the first round has been played fails on every tick.
_SOCCER_CURRENT_HISTORY_MIN_SEASON_DAYS = 7


def _soccer_current_history_step(league: str, soccer_root: Path, python_exe: str) -> RefreshStep | None:
    """Refetch this league's CURRENT-season ratings history once it goes stale.

    THE GAP. `_soccer_history_step` fetches only when files are MISSING and only
    COMPLETED seasons, so team ratings never see the season being played:
    measured 2026-10-05 on the fleet, `team_history/teams_2025.csv` ended
    2026-05-24 and no `matches_2026.csv` existed, so every 2026-27 rating was
    built from 2025-26 and earlier (findings 2026-10-05 soccer_xg_totals_bias).

    Same file families `_load_team_ratings` already globs (`teams_*.csv` for the
    five Understat leagues, `matches_*.csv` for the four goals-rated leagues), so
    nothing downstream changes shape: the ratings simply include this season.
    MLS ratings are a live ASA fetch and need no step.

    OFF BY DEFAULT (`SYNDICATE_SOCCER_CURRENT_HISTORY`). Once on, a promoted club
    a few matches in is rated from those few rows rather than
    PROMOTED_TEAM_RATING; how that case is handled is being measured first
    (lane `soccer-team-history-current-season`), and this switch is what keeps
    the step inert until then.
    """
    if str(os.environ.get(_SOCCER_CURRENT_HISTORY_ENV) or "").strip().lower() not in {"1", "true", "on", "yes"}:
        return None
    if league == "mls":
        return None
    if league in _SOCCER_GOALS_BASED_RATING_LEAGUES:
        kind, subdir, stem = "matches", "history", "matches"
    else:
        kind, subdir, stem = "teams", "team_history", "teams"
    try:
        season = int(soccer_default_season(league))
        season_start, _season_end = soccer_season_date_range(league, season)
        elapsed_days = (central_today() - season_start).days
    except Exception:
        # UNKNOWN DECLINES, as in `_soccer_players_step`.
        return None
    if elapsed_days < _SOCCER_CURRENT_HISTORY_MIN_SEASON_DAYS:
        return None
    target_dir = soccer_root / league / subdir
    target = target_dir / f"{stem}_{season}.csv"
    try:
        age_days = (time.time() - target.stat().st_mtime) / 86400.0
    except FileNotFoundError:
        age_days = None
    except Exception:
        # Unreadable is not stale.
        return None
    if age_days is not None and age_days < _SOCCER_CURRENT_HISTORY_REFRESH_DAYS:
        return None
    print(
        f"SOCCER_CURRENT_HISTORY_STALE league={league} kind={kind} season={season} file={target} "
        f"age_days={'absent' if age_days is None else round(age_days, 1)}",
        file=sys.stderr,
        flush=True,
    )
    return RefreshStep(
        name=f"soccer_{league}_history_current",
        # Both phases, matching the other history steps: the autorun launches with
        # --phase live, so a pregame-only prerequisite would never run there.
        phases=("pregame", "live"),
        # Full refreshes only (lane `soccer-live-lane-priority`, 2026-10-10): the soccer-live fast
        # autorun must carry only the in-play captures. Fleet sweeps run mode=full, so unchanged.
        modes=("full",),
        cwd=REPO_ROOT,
        command=(
            python_exe,
            "scripts/fetch_soccer_history_local.py",
            "--league",
            league,
            "--kind",
            kind,
            # CURRENT season only: completed seasons do not change.
            "--seasons",
            str(season),
            "--out-dir",
            str(target_dir),
        ),
        description=f"Refresh {league}'s current-season {kind} history for the team ratings.",
    )


_SOCCER_FD_XG_ENV = "SYNDICATE_SOCCER_FD_XG_HISTORY"
_SOCCER_FD_XG_LEAGUES = ("epl", "la_liga", "bundesliga", "serie_a", "ligue_1")


def _soccer_fd_xg_step(league: str, soccer_root: Path, python_exe: str) -> RefreshStep | None:
    """Fetch football-data.co.uk's current-season file (with per-match xG, shots and closing prices) for a big-five league.

    WHY. Understat, the source of the big five's xG ratings, has served a maintenance page since 2026-11-03, so
    `team_history/teams_<season>.csv` is frozen (lane soccer-owner; `.syndicate/findings_2027-01-01_soccer_shot_quality_replacement.md`).
    football-data.co.uk publishes per-match `HxG`/`AxG` for the big five (r 0.93-0.95 with Understat's on the
    Aug-Oct 2026 overlap). Source: https://www.football-data.co.uk (free CSV downloads; their disclaimer page restricts
    nothing beyond liability and gambling notices).

    STEP A ONLY. This fetches into `<league>/fd_xg/matches_<season>.csv`, a directory NOTHING reads yet: the ratings,
    the splice and the sims are unchanged. Wiring it into ratings is a betting change (soccer prices) and waits for its
    own test, a window and a LOAD YES.

    OFF BY DEFAULT (`SYNDICATE_SOCCER_FD_XG_HISTORY`; absent = OFF = no step). One polite request per league per day.
    """
    if str(os.environ.get(_SOCCER_FD_XG_ENV) or "").strip().lower() not in {"1", "true", "on", "yes"}:
        return None
    if league not in _SOCCER_FD_XG_LEAGUES:
        return None
    try:
        season = int(soccer_default_season(league))
        season_start, _season_end = soccer_season_date_range(league, season)
        if (central_today() - season_start).days < _SOCCER_CURRENT_HISTORY_MIN_SEASON_DAYS:
            return None
    except Exception:
        return None
    target_dir = soccer_root / league / "fd_xg"
    target = target_dir / f"matches_{season}.csv"
    try:
        age_days = (time.time() - target.stat().st_mtime) / 86400.0
    except FileNotFoundError:
        age_days = None
    except Exception:
        return None
    if age_days is not None and age_days < _SOCCER_CURRENT_HISTORY_REFRESH_DAYS:
        return None
    return RefreshStep(
        name=f"soccer_{league}_fd_xg",
        phases=("pregame", "live"),
        modes=("full",),
        cwd=REPO_ROOT,
        command=(
            python_exe,
            "scripts/fetch_soccer_history_local.py",
            "--league", league,
            "--kind", "matches",
            "--seasons", str(season),
            "--out-dir", str(target_dir),
        ),
        description=f"Fetch {league}'s football-data.co.uk current-season file (xG, shots, closes). Read by nothing yet.",
    )


def _soccer_live_scope(date_str: str) -> dict[str, list[str]]:
    """{league: [espn_event_id, ...]} for matches ACTUALLY IN PLAY right now.

    THE ECONOMY OF THE LIVE REFRESH LIVES HERE. Soccer's cost is dominated by
    player props, which OddsAPI prices at ONE CALL PER EVENT. A 60s refresh over
    the whole slate is ~10 league calls + ~90 event calls per tick -- on the
    order of 130k calls/day against a 5M cap, for a sport where at most a
    handful of matches are in play at once. Scoped to those, the same cadence
    costs single digits per tick.

    Read from `live_state_<date>.json`, whose `games` map ALREADY means "in
    play" -- `poll_soccer_live_state` keeps it separate from `match_box`
    precisely so a finished match cannot present as live. No new source, no new
    request, and the one signal that is already correct.

    Returns {} on any failure, which yields NO live steps rather than
    unscoped ones -- the safe direction, since the failure mode of guessing
    wrong here is a bill.
    """
    scope: dict[str, list[str]] = {}
    try:
        from syndicate.features.soccer.sources import live_state_payload
    except Exception:
        return scope
    for league in _SOCCER_LEAGUE_SLUGS:
        try:
            payload = live_state_payload(league, date_str)
        except Exception:
            continue
        games = payload.get("games") if isinstance(payload, dict) else None
        if isinstance(games, dict) and games:
            scope[league] = [str(k) for k in games]
    return scope



def _build_soccer_steps(args: argparse.Namespace) -> list[RefreshStep]:
    python_exe = _venv_python(REPO_ROOT)
    soccer_root = _local_source_bundle_root("soccer")
    # Same treatment as _active_sports_for_date() gives MLB/NBA/etc a season
    # window: each of the 10 leagues has its own calendar (MLS Feb-Dec vs the
    # European Aug-May leagues), so skip building steps for leagues that are
    # out of season for args.date entirely, rather than running -- and always
    # sequentially executing -- all 30 steps every tick regardless of season.
    try:
        active_leagues = set(soccer_active_leagues_for_date(args.date))
    except Exception:
        active_leagues = set(_SOCCER_LEAGUE_SLUGS)
    league_slugs = tuple(league for league in _SOCCER_LEAGUE_SLUGS if league in active_leagues)

    # PER-LEAGUE SCOPE (#282). Without --soccer-leagues this is every active
    # league, i.e. exactly the previous behaviour; the flag exists so the
    # refresh-worker launcher can spend one JOB on one league-date instead of
    # one job on all of them. Why that matters is a concurrency argument, not
    # a throughput one: `_has_pending_external_contract` re-claims a wedged
    # manifest on EVERY poll tick with nothing bounding how many claims run at
    # once, so the steady-state overlap of a runaway is
    # job_duration / poll_interval. Shrinking the job shrinks the overlap and
    # the per-overlap footprint. See the #282 todo entry for the measured
    # numbers -- and note it BOUNDS that failure, it does not remove it.
    requested_text = str(getattr(args, "soccer_leagues", "") or "").strip()
    if requested_text:
        requested = tuple(
            slug for slug in (part.strip().lower() for part in requested_text.split(",")) if slug
        )
        unknown = [slug for slug in requested if slug not in _SOCCER_LEAGUE_SLUGS]
        if unknown:
            # Loud, not empty. An unrecognised slug silently producing zero
            # steps is indistinguishable from "that league is out of season",
            # and a soccer refresh that quietly does nothing is precisely the
            # failure that hid the broken sim for two sessions.
            raise SystemExit(
                f"--soccer-leagues named unknown league(s): {', '.join(unknown)}. "
                f"Known: {', '.join(_SOCCER_LEAGUE_SLUGS)}"
            )
        selected = tuple(league for league in league_slugs if league in set(requested))
        skipped_inactive = [slug for slug in requested if slug not in set(league_slugs)]
        # Attributable zero: distinguishes "asked for a league that is out of
        # season on this date" from "asked for nothing" from "the active-league
        # lookup itself failed". All three previously rendered as an empty step
        # list.
        print(
            f"SOCCER_LEAGUE_SCOPE date={args.date} requested={','.join(requested)} "
            f"active={','.join(league_slugs) or 'none'} selected={','.join(selected) or 'none'} "
            f"skipped_out_of_season={','.join(skipped_inactive) or 'none'}",
            file=sys.stderr,
            flush=True,
        )
        league_slugs = selected

    # LIVE-PHASE ODDS, SCOPED TO MATCHES IN PLAY.
    #
    # BUILT HERE, PREPENDED BELOW, AND THE ORDER IS THE POINT (`#520`).
    #
    # These steps used to be appended LAST, behind every league's sim rebuild.
    # The comment above the pregame loop in this same function already records
    # what that costs: `The run does not reach the end`, dying reproducibly at
    # around step 27 of ~50, and the fix there was to move the cheap captures
    # ahead of the expensive sims. The live captures were added later and
    # landed at the back, so they inherited the starvation the reorder had just
    # removed -- and they are the steps with the least tolerance for it: a
    # pregame price that misses a cycle drifts, a live price that misses one is
    # deleted from the board by `opportunity_gate`'s 900s ceiling.
    #
    # Measured 2026-08-22: soccer board quote age p50 23,941s (6.7h), max
    # 49,626s (13.8h), zero live rows published, while primeira_liga had a match
    # in play and its live_state artifact said so.
    #
    # Same steps, same call volume, different order -- the identical argument
    # the pregame reorder makes, applied to the half that was still wrong. And
    # it makes the tick overrun survivable rather than fatal: a run that dies
    # mid-list now loses sims and picks, having already captured every live
    # price in its first seconds.
    #
    # `soccer_{league}_odds` / `_props` are pregame-only, so soccer prices were
    # NEVER refreshed while a match was running: the card's `betting` block sat
    # frozen at the last pregame sweep, and the board reported
    # `no_two_sided_market_price` on 19 of 19 live rows (measured 2026-08-21).
    #
    # These are SEPARATE steps rather than widened phases, so the pregame path
    # is untouched and the live path can carry a scope the pregame one must not
    # have. Emitted ONLY for leagues with a match in play, which is what makes a
    # 60s cadence affordable.
    live_steps: list[RefreshStep] = []
    live_scope = _soccer_live_scope(args.date) if args.date else {}
    for league, event_ids in sorted(live_scope.items()):
        if league not in active_leagues:
            continue
        live_steps.append(
            RefreshStep(
                name=f"soccer_{league}_odds_live",
                phases=("live",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/fetch_soccer_oddsapi_odds_local.py",
                    "--league", league,
                    "--out", str(soccer_root / league / "api" / "odds" / "game_odds_current.csv"),
                ),
                description=f"LIVE {league} game odds ({len(event_ids)} in play).",
            )
        )
        if not soccer_league_has_sim(league):
            continue
        live_steps.append(
            RefreshStep(
                name=f"soccer_{league}_props_live",
                phases=("live",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/fetch_soccer_oddsapi_props_local.py",
                    "--league", league,
                    "--event-ids", ",".join(sorted(event_ids)),
                    # SAME PATH the pregame step writes -- `props/{date}.csv`.
                    # A live capture landing anywhere else would be a file
                    # nothing reads, which is the shape of a refresh that
                    # "succeeds" every tick and changes nothing on the board.
                    "--out", str(soccer_root / league / "props" / f"{args.date}.csv"),
                ),
                description=f"LIVE {league} player props, scoped to {len(event_ids)} in play.",
            )
        )

    pinned_date = str(getattr(args, "soccer_date", "") or "").strip()
    # Lane `soccer-pregame-odds-lane`: a future-dated pregame run (refresh-worker's
    # look-ahead) simulates only its own date. "" = the unchanged scope.
    anchor_date = "" if pinned_date else _soccer_lookahead_anchor_date(args)
    if anchor_date:
        print(
            f"SOCCER_LOOKAHEAD_DATE_ANCHOR date={anchor_date} phase={getattr(args, 'phase', '')} "
            f"horizon_days_unanchored={_SOCCER_SIM_HORIZON_DAYS}",
            file=sys.stderr,
            flush=True,
        )
    # `poll_soccer_live_state` is cheap and it is what WRITES the artifact
    # `_soccer_live_scope` reads, so leaving it at the back of a list that does
    # not reach its end would let the scope this whole block depends on go
    # stale exactly when matches are running. The live-lens loop writes the same
    # artifact on its own tick, so this is belt-and-braces rather than the only
    # writer -- but a cheap step queued behind the expensive ones is the mistake
    # this reorder exists to stop making.
    for league in league_slugs:
        live_steps.append(
            RefreshStep(
                name=f"soccer_{league}_live_state",
                phases=("live",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/poll_soccer_live_state.py",
                    "--league",
                    league,
                    "--date",
                    args.date,
                    "--source-root",
                    str(soccer_root),
                    "--out-root",
                    str(soccer_root),
                ),
                description=f"Refresh {league} live match state and win-probability artifacts.",
            )
        )

    steps: list[RefreshStep] = []
    steps.extend(live_steps)
    # Competitions registered WITHOUT a model (the UEFA cups, lane
    # `soccer-uefa-competitions`) take only the model-free steps: schedule,
    # game odds and live state. Ratings history, rosters, player props (one
    # OddsAPI call per event, with nothing to price them against), the sim and
    # picks all need per-league ratings these competitions do not have -- a
    # sim here would rate every club at a silent league-average 0.0.
    sim_league_slugs = tuple(league for league in league_slugs if soccer_league_has_sim(league))
    for league in sim_league_slugs:
        history_step = _soccer_history_step(league, soccer_root, python_exe)
        if history_step is not None:
            steps.append(history_step)
        current_history_step = _soccer_current_history_step(league, soccer_root, python_exe)
        if current_history_step is not None:
            steps.append(current_history_step)
        fd_xg_step = _soccer_fd_xg_step(league, soccer_root, python_exe)
        if fd_xg_step is not None:
            steps.append(fd_xg_step)
    # BEFORE the schedule/sim steps below, because those READ the roster this
    # writes. A refetch that lands after the sim has already run is a refetch
    # that takes a day to matter.
    for league in sim_league_slugs:
        players_step = _soccer_players_step(league, soccer_root, python_exe)
        if players_step is not None:
            steps.append(players_step)
        # Lane `soccer-roster-refresh`: the roster the departed-player rescue reads.
        rosters_step = _soccer_rosters_step(league, soccer_root, python_exe)
        if rosters_step is not None:
            steps.append(rosters_step)
    for league in league_slugs:
        branding_step = _soccer_uefa_branding_step(league, soccer_root, python_exe)
        if branding_step is not None:
            steps.append(branding_step)
    full_rebuild_leagues = _soccer_schedule_full_rebuild_leagues(league_slugs, soccer_root)
    for league in league_slugs:
        steps.append(
            _soccer_schedule_step(league, soccer_root, python_exe, allow_full=league in full_rebuild_leagues)
        )
    # CAPTURE BEFORE SIMULATE (`#433`). These two loops used to sit AFTER the
    # `artifacts` sim loop below, and that ordering was silently costing three
    # leagues their odds entirely.
    #
    # THE MEASUREMENT. The soccer pregame run is 50 steps for 10 leagues, and
    # they are grouped BY KIND, not by league -- every league's schedule, then
    # every league's sim, then every league's odds, and so on. Read off
    # `/api/ops/odds-refresh/plan` on production 2026-08-14:
    #
    #      1-10   schedules
    #     11-20   artifacts        <- TEN soccer sims, minutes each
    #     21-30   odds             <- seconds each, 1.46 credits/call
    #     31-40   props
    #     41-50   picks
    #
    # The run does not reach the end. The boundary was exact and reproducible
    # in the shard (`soccer_source/tracking/book_quotes/2026-08-14.jsonl`):
    #
    #     soccer_eredivisie_odds          #27   captured 2026-08-14T13:16Z
    #     soccer_primeira_liga_odds       #28   captured 2026-08-10T20:54Z
    #     soccer_championship_odds        #29   captured 2026-08-11T00:54Z
    #     soccer_belgian_pro_league_odds  #30   captured 2026-08-10T20:54Z
    #
    # It dies between 27 and 28. Three leagues went 3.6 DAYS without an odds
    # capture -- including three of that day's four fixtures, two hours from
    # kickoff -- and steps 31-50 (props and picks) never ran for ANY league,
    # which is the same reason soccer projection coverage sat at 30%.
    #
    # WHY REORDERING IS THE RIGHT FIX AND NOT A WORKAROUND. The cheap steps were
    # queued behind the expensive ones for no reason: `build_soccer_artifacts.py`
    # does not read `game_odds_current.csv`, so the sim has NO dependency on the
    # capture. Odds and props are pure OddsAPI captures that take seconds; the
    # sims take minutes and are what exhausts the run. Putting capture first
    # makes odds coverage independent of whether the sims finish, and costs
    # nothing extra -- same steps, same call volume, different order.
    #
    # `picks` STAYS LAST and must: it grades simulated projections *against*
    # captured odds (`build_soccer_picks.py:149` reads `game_odds_current.csv`,
    # and bails when either input is missing), so it depends on both loops
    # above it.
    #
    # This does not explain WHY the run stops at ~27 steps -- time budget,
    # memory, or a step timeout is still unnamed. It removes the consequence,
    # not the cause, and the cause is still worth finding: a run that dies
    # mid-list will now lose sims and picks instead of odds, which is the
    # cheaper thing to lose but still a loss.
    for league in league_slugs:
        steps.append(
            RefreshStep(
                name=f"soccer_{league}_odds",
                phases=("pregame",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/fetch_soccer_oddsapi_odds_local.py",
                    "--league",
                    league,
                    "--out",
                    str(soccer_root / league / "api" / "odds" / "game_odds_current.csv"),
                ),
                description=f"Capture {league} game-level odds (h2h/totals/spreads) from The Odds API.",
            )
        )
    for league in league_slugs:
        # UEFA competitions (no model) take props ONLY near kickoff (lane soccer-uefa-followups, user
        # 2026-10-21): far-out UEFA events return almost nothing and every listed event costs a call on
        # every run. Domestic leagues are unchanged. Their btts/corners take the wider game-markets window
        # (lane uefa-corners-window): with the 24h one, tomorrow's UEFA matches reached the board with no corners.
        horizon = () if soccer_league_has_sim(league) else (
            "--max-hours-ahead", str(_SOCCER_UEFA_PROPS_HORIZON_HOURS),
            "--game-markets-max-hours-ahead", str(_SOCCER_UEFA_GAME_MARKETS_HORIZON_HOURS),
        )
        steps.append(
            RefreshStep(
                name=f"soccer_{league}_props",
                phases=("pregame",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/fetch_soccer_oddsapi_props_local.py",
                    "--league",
                    league,
                    *horizon,
                    "--out",
                    str(soccer_root / league / "props" / f"{args.date}.csv"),
                ),
                description=f"Capture {league} player-prop odds (anytime scorer, shots, etc.) from The Odds API.",
            )
        )
    for league in sim_league_slugs:
        steps.append(
            RefreshStep(
                name=f"soccer_{league}_artifacts",
                # `#520`. A LEAGUE WITH A MATCH IN PLAY DROPS OUT OF THE LIVE PHASE
                # HERE, and this is what pays for the rest of the change.
                #
                # This is the expensive step -- `build_soccer_artifacts.py`, the sim
                # rebuild, the thing this function's own comment blames for the run
                # dying around step 27. It ran on EVERY live tick, and the live tick
                # is 60 seconds.
                #
                # Two reasons it should not:
                #
                #  1. It rebuilds a PREGAME artifact. The sim is built from schedule
                #     and ratings, not from match state; re-running it while a match
                #     is under way produces the same numbers at the cost of the
                #     whole tick budget. The board's live view comes from
                #     `live_projection_join` and the live re-sim, not from here.
                #  2. Widening the launcher's league scope to include in-play
                #     leagues (`_due_leagues_for_sport`, same `#520`) would otherwise
                #     MULTIPLY this: one sim rebuild per live league per 60s, on a
                #     box that was already at 89.9% of 2048MB. The scope fix and this
                #     one have to ship together or the scope fix makes the overrun
                #     worse than it found it.
                #
                # Leagues NOT in play keep `live` and so keep rebuilding through a
                # long live phase -- which matters because the phase is GLOBAL, so
                # soccer sits in "live" for the whole of an MLB evening whether or
                # not any soccer is playing. Dropping `live` unconditionally would
                # stop soccer's sims for hours at a time.
                phases=("pregame",) if league in live_scope else ("pregame", "live"),
                # Full refreshes only (lane `soccer-live-lane-priority`, 2026-10-10): the soccer-live fast
                # autorun must carry only the in-play captures. Fleet sweeps run mode=full, so unchanged.
                modes=("full",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/build_soccer_artifacts.py",
                    "--league",
                    league,
                    *_soccer_artifact_scope_args(league, args.date, pinned_date=pinned_date, anchor_date=anchor_date),
                    "--source-root",
                    str(soccer_root),
                    "--out-root",
                    str(soccer_root),
                ),
                description=f"Refresh {league}'s current-week simulation, props, and recommendation artifacts.",
            )
        )
    for league in sim_league_slugs:
        steps.append(
            RefreshStep(
                name=f"soccer_{league}_picks",
                phases=("pregame",),
                # Full refreshes only (lane `soccer-live-lane-priority`, 2026-10-10): the soccer-live fast
                # autorun must carry only the in-play captures. Fleet sweeps run mode=full, so unchanged.
                modes=("full",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/build_soccer_picks.py",
                    "--league",
                    league,
                    *_soccer_artifact_scope_args(league, args.date, pinned_date=pinned_date, anchor_date=anchor_date),
                    "--source-root",
                    str(soccer_root),
                    "--out-root",
                    str(soccer_root),
                ),
                description=f"Grade {league}'s simulated projections against captured odds into an EV/edge picks artifact.",
            )
        )

    # DISPLAY-ONLY UEFA PROJECTIONS (lane `uefa-display-sims`, user 2026-12-08 "yeah thats the whole point of our
    # app"). NOT ADDED AT ALL unless `SYNDICATE_SOCCER_UEFA_PROJECTIONS` is on, so with it absent the step list is
    # byte-identical to before. One step, not three: the script throttles ratings (weekly), projections (hourly)
    # and grades (6h) on its own clock, so the 60s `live` cadence costs a spawn. Both phases for the reason the
    # checklist below gives: refresh-worker runs phase=live, where a pregame-only step never executes. It writes
    # only `<soccer_root>/uefa_model/` and `<comp>/api/projections/`, which nothing that prices or bets reads.
    if soccer_uefa_projections_enabled() and not pinned_date and any(
        league in active_leagues for league in ("ucl", "uel", "uecl")
    ):
        steps.append(
            RefreshStep(
                name="soccer_uefa_display_model",
                phases=("pregame", "live"),
                modes=("full",),
                cwd=REPO_ROOT,
                command=(
                    python_exe,
                    "scripts/run_uefa_model_refresh.py",
                    "--date",
                    args.date,
                    "--source-root",
                    str(soccer_root),
                ),
                description="Display-only UEFA ratings (weekly), projections (hourly) and per-cell grades (6h); never priced.",
            )
        )

    # THE INPUT GATE, ONCE, LAST. `model_engine_standard.md` §1 mandates a
    # gating input checklist per engine; soccer's has existed since 2026-08-18
    # and had NO CALLER anywhere in the repo, so it had never run on the worker.
    # Measured 2026-09-07: production held 20 MLB `sim_input_report`s and ZERO
    # soccer ones, which means nobody could answer "is this engine's input
    # surface fed" for soccer at all. MLB's equivalent runs from
    # `run_mlb_daily_sim_job.py` and publishes the same artifact family.
    #
    # ONCE, not per league: the script audits eredivisie as the representative
    # league and the answer is about the ENGINE's wiring, which is shared. Ten
    # invocations would cost ten history reads for one answer.
    #
    # LAST, so it audits the state this tick just built rather than the previous
    # one -- steps run in order.
    #
    # `--warn-only` because a non-zero exit here marks the refresh step FAILED,
    # and an input alarm must not take down the build it is auditing. Same flag
    # MLB's caller passes. The report is the instrument; the exit code is for a
    # human running it by hand.
    steps.append(
        RefreshStep(
            name="soccer_sim_input_checklist",
            # BOTH PHASES, and this is load-bearing: refresh-worker runs with
            # `SYNDICATE_LIVE_ODDS_REFRESH_PHASE=live` (read off the live service
            # 2026-09-07), so a pregame-only step NEVER EXECUTES there. The
            # soccer artifact steps above already carry `live` for the same
            # reason. A gate that cannot run is worse than no gate: it reports
            # nothing and looks armed.
            #
            # `--min-interval-hours 6` is what makes `live` affordable -- the
            # script exits before touching disk when today's report is fresh, so
            # the 60s cadence costs a process spawn, not a ratings build.
            phases=("pregame", "live"),
            # Full refreshes only (lane `soccer-live-lane-priority`, 2026-10-10): the soccer-live fast
            # autorun must carry only the in-play captures. Fleet sweeps run mode=full, so unchanged.
            modes=("full",),
            cwd=REPO_ROOT,
            command=(
                python_exe,
                "scripts/soccer_sim_input_checklist.py",
                "--publish",
                "--warn-only",
                # 1h, not 6. The throttle exists so a 60s `live` cadence does not
                # pay for a ratings build every tick -- 1h already achieves that
                # (32s of work per hour, worst case, measured). 6h additionally
                # made the gate unable to CONFIRM A FIX on the same day it
                # landed: the 19:42:35Z report would have suppressed every run
                # until 01:42Z, including the one meant to verify the
                # espn_match_stats seed. An audit you cannot re-run after
                # changing an input is not an audit, it is a daily snapshot.
                "--min-interval-hours",
                "1",
            ),
            description="Audit which soccer sim-engine inputs are CONSUMED but UNPOPULATED, and publish the bounded result so production is readable.",
        )
    )
    return steps


REGISTRY: dict[str, SportSpec] = {
    "mlb": SportSpec(
        slug="mlb",
        source_repo_name="mlb_source",
        mirror_script_name="refresh_mlb_source_mirror.ps1",
        step_builder=_build_mlb_steps,
        ingest_contract_kind="artifact_bundle_or_existing_mirror",
        ingest_contract_notes="Hosted-safe ingest can rebuild from existing files under data/mlb_source or from a published MLB artifact bundle root via SYNDICATE_ARTIFACT_ROOT_MLB.",
        notes="Uses the source OddsAPI and live-lens helpers through a Syndicate-owned runner that materializes the MLB artifact bundle contract.",
    ),
    "nba": SportSpec(
        slug="nba",
        source_repo_name="nba_source",
        mirror_script_name="refresh_nba_source_mirror.ps1",
        step_builder=_build_nba_steps,
        ingest_contract_kind="artifact_bundle_or_existing_mirror",
        ingest_contract_notes="Hosted-safe ingest can rebuild from existing files under data/nba_source or from a published NBA artifact bundle root via SYNDICATE_ARTIFACT_ROOT_NBA.",
        notes="Uses the Syndicate NBA props runner, which reuses local source outputs or an existing artifact bundle, regenerates the raw OddsAPI snapshot locally, runs both prediction branches through Syndicate-owned helpers, uses a fully local SmartSim compatibility bridge, and writes props_predictions_<date>.csv, props_edges_<date>.csv, props_recommendations_<date>.csv, and supporting SmartSim artifacts without importing source runtime modules.",
    ),
    "nhl": SportSpec(
        slug="nhl",
        source_repo_name="nhl_source",
        mirror_script_name="refresh_nhl_source_mirror.ps1",
        step_builder=_build_nhl_steps,
        ingest_contract_kind="artifact_bundle_or_existing_mirror",
        ingest_contract_notes="Hosted-safe ingest can rebuild from existing files under data/nhl_source or from a published NHL artifact bundle root via SYNDICATE_ARTIFACT_ROOT_NHL.",
        notes="Refreshes both team odds and player props using the source CLI instead of a new Syndicate fetcher.",
    ),
    "nfl": SportSpec(
        slug="nfl",
        source_repo_name="NFL-Betting",
        mirror_script_name="refresh_nfl_source_mirror.ps1",
        step_builder=_build_nfl_steps,
        ingest_contract_kind="artifact_bundle_or_existing_mirror",
        ingest_contract_notes="Hosted-safe ingest can rebuild from existing files under data/nfl_source or from a published NFL artifact bundle root via SYNDICATE_ARTIFACT_ROOT_NFL.",
        notes="Uses the source team's JSON odds snapshot plus weekly player-props CSV flow.",
    ),
    "wnba": SportSpec(
        slug="wnba",
        source_repo_name="wnba_source",
        mirror_script_name="refresh_wnba_source_mirror.ps1",
        step_builder=_build_wnba_steps,
        ingest_contract_kind="artifact_bundle_or_existing_mirror",
        ingest_contract_notes="Hosted-safe ingest can rebuild from existing files under data/wnba_source or from a published WNBA artifact bundle root via SYNDICATE_ARTIFACT_ROOT_WNBA.",
        notes="Uses the Syndicate WNBA props runner, which reuses local source outputs or an existing artifact bundle, regenerates the raw OddsAPI snapshot locally, runs both prediction branches through Syndicate-owned helpers, uses the same fully local SmartSim compatibility bridge, and writes props_predictions_<date>.csv, props_edges_<date>.csv, props_recommendations_<date>.csv, and supporting SmartSim artifacts without importing source runtime modules.",
    ),
    "ncaab": SportSpec(
        slug="ncaab",
        source_repo_name="NCAAB",
        mirror_script_name="refresh_ncaab_source_mirror.ps1",
        step_builder=_build_ncaab_steps,
        ingest_contract_kind="existing_raw_outputs",
        ingest_contract_notes="Hosted-safe ingest can rebuild the local API bundle from the mirrored raw bundle under data/ncaab_source/raw_outputs.",
        notes="Uses the existing TheOddsAPI adapter through a Syndicate-owned runner so period markets keep the same event-level fetch behavior while the planner stops shelling directly into the source CLI.",
    ),
    "wncaab": SportSpec(
        slug="wncaab",
        source_repo_name="WNCAAB",
        # No mirror exists for this sport; the live loop runs with skip_mirror (the default).
        mirror_script_name="refresh_wncaab_source_mirror.ps1",
        step_builder=_build_wncaab_steps,
        ingest_contract_kind="existing_raw_outputs",
        ingest_contract_notes="Syndicate-owned from the start: raw outputs under data/wncaab_source/raw_outputs and the shared quote log.",
        notes="NCAAB's TheOddsAPI runner with --league wncaab (basketball_wncaab, quarter + half segments).",
    ),
    "ncaaf": SportSpec(
        slug="ncaaf",
        source_repo_name="NCAAFCompare",
        mirror_script_name="refresh_ncaaf_source_mirror.ps1",
        step_builder=_build_ncaaf_steps,
        ingest_contract_kind="artifact_bundle_or_existing_mirror",
        ingest_contract_notes="Hosted-safe ingest can rebuild from existing files under data/ncaaf_source or from a published NCAAF artifact bundle root via SYNDICATE_ARTIFACT_ROOT_NCAAF.",
        notes="Uses a Syndicate-owned NCAAF lines runner that reads and writes the local artifact bundle contract instead of calling the sibling fetch script directly.",
    ),
    "soccer": SportSpec(
        slug="soccer",
        source_repo_name="soccer_source",
        mirror_script_name="",
        step_builder=_build_soccer_steps,
        ingest_contract_kind="artifact_bundle_or_existing_mirror",
        ingest_contract_notes="Hosted-safe ingest can rebuild from existing files under data/soccer_source; there is no vendored source repo or mirror script to pull from.",
        notes="Uses Syndicate-owned soccer schedule/artifact/live-state builders (SoccerSim engine) across all 10 leagues; there is no bookmaker odds ingestion, so recommendations are simulation-derived.",
    ),
}


def _ingest_is_hosted_safe(spec: SportSpec) -> bool:
    return spec.ingest_contract_kind in {"existing_mirror_artifacts", "existing_raw_outputs", "artifact_bundle_or_existing_mirror"}


def _generation_payload(spec: SportSpec, *, execution_mode: str, source_root: Path) -> dict[str, Any]:
    if execution_mode == "source" and spec.slug == "mlb":
        return {
            "kind": "local_artifact_bundle",
            "source_dependency": "local_artifact_bundle",
            "hosted_safe": True,
            "source_repo": str(source_root),
            "steps": [],
        }
    if execution_mode == "source" and spec.slug in {"nba", "wnba"}:
        return {
            "kind": "local_artifact_bundle",
            "source_dependency": "local_artifact_bundle",
            "hosted_safe": True,
            "source_repo": str(source_root),
            "steps": [],
        }
    if execution_mode == "source" and spec.slug == "nhl":
        return {
            "kind": "local_artifact_bundle",
            "source_dependency": "local_artifact_bundle",
            "hosted_safe": True,
            "source_repo": str(source_root),
            "steps": [],
        }
    if execution_mode == "source" and spec.slug in {"ncaab", "wncaab"}:
        return {
            "kind": "local_raw_outputs",
            "source_dependency": "local_raw_outputs",
            "hosted_safe": True,
            "source_repo": str(source_root),
            "steps": [],
        }
    if execution_mode == "source" and spec.slug == "ncaaf":
        return {
            "kind": "local_artifact_bundle",
            "source_dependency": "local_artifact_bundle",
            "hosted_safe": True,
            "source_repo": str(source_root),
            "steps": [],
        }
    if execution_mode == "source" and spec.slug == "soccer":
        return {
            "kind": "local_artifact_bundle",
            "source_dependency": "local_artifact_bundle",
            "hosted_safe": True,
            "source_repo": str(source_root),
            "steps": [],
        }
    return {
        "kind": "source_repo" if execution_mode == "source" else "none",
        "source_dependency": "source_repo" if execution_mode == "source" else "none",
        "hosted_safe": execution_mode != "source",
        "source_repo": str(source_root),
        "steps": [],
    }


def _ingestion_payload(spec: SportSpec, *, skip_mirror: bool, execution_mode: str) -> dict[str, Any] | None:
    if skip_mirror:
        return None
    source_dependency = "source_repo_artifacts"
    if execution_mode == "ingest" and _ingest_is_hosted_safe(spec):
        source_dependency = "local_artifacts"
    elif execution_mode == "source" and spec.slug in {"ncaab", "wncaab"}:
        source_dependency = "local_artifacts"
    elif execution_mode == "source" and spec.slug in {"mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "soccer"}:
        source_dependency = "local_artifact_bundle"
    return {
        "kind": "mirror_script",
        "source_dependency": source_dependency,
        "hosted_safe": execution_mode == "ingest" and _ingest_is_hosted_safe(spec),
        "contract": {
            "kind": spec.ingest_contract_kind,
            "notes": spec.ingest_contract_notes,
        },
        "step": None,
    }


def _parse_sports(raw: str) -> list[str]:
    cleaned = [part.strip().lower() for part in str(raw or "all").split(",") if part.strip()]
    if not cleaned or cleaned == ["all"]:
        return list(REGISTRY.keys())
    unknown = [sport for sport in cleaned if sport not in REGISTRY]
    if unknown:
        raise ValueError(f"Unknown sport(s): {', '.join(sorted(unknown))}")
    return cleaned


def _resolve_execution_mode(raw: str | None, *, mirror_only: bool = False) -> str:
    if mirror_only:
        return "ingest"
    value = str(raw or "source").strip().lower()
    if value in {"source", "ingest"}:
        return value
    raise ValueError("execution_mode must be 'source' or 'ingest'.")


def _serial_sport_refresh_enabled() -> bool:
    return str(os.environ.get("SYNDICATE_SERIAL_SPORT_REFRESH") or "").strip().lower() in {"1", "true", "yes", "on"}


def _refresh_step_timeout_seconds() -> int:
    timeout_value = str(os.environ.get("SYNDICATE_REFRESH_STEP_TIMEOUT_SECONDS") or "").strip()
    if timeout_value:
        try:
            return max(1, int(timeout_value))
        except ValueError:
            pass
    return _DEFAULT_REFRESH_STEP_TIMEOUT_SECONDS


def _odds_lane_step_deadline_enabled() -> bool:
    """`SYNDICATE_ODDS_LANE_STEP_DEADLINE`: absent = ON; off / 0 / false / no = today's
    behaviour. See `_ODDS_LANE_STEP_DEADLINE_ENV`."""
    raw = str(os.environ.get(_ODDS_LANE_STEP_DEADLINE_ENV) or "").strip().lower()
    return raw not in {"0", "off", "false", "no"}


def _sport_step_timeout_seconds(sport: str) -> float | None:
    """`SYNDICATE_REFRESH_STEP_TIMEOUT_SECONDS__<SPORT>` (e.g. `..._SECONDS__NBA`): a
    deadline for every step of ONE sport. Absent or unparseable = none."""
    raw = str(os.environ.get(f"SYNDICATE_REFRESH_STEP_TIMEOUT_SECONDS__{str(sport or '').upper()}") or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _effective_step_timeout_seconds(step: RefreshStep) -> float:
    """The run-wide deadline, tightened by the step's own while the switch is on."""
    base = _refresh_step_timeout_seconds()
    own = getattr(step, "timeout_seconds", None)
    if own is not None and _odds_lane_step_deadline_enabled():
        return min(float(base), float(own))
    return base


# `#390`. The refresh date, for the sim ledger. A module global because
# RefreshStep is frozen and does not carry the date, and threading it through
# every step builder would be a far larger change than the ledger warrants.
# Absent means the ledger records under 'unknown' rather than guessing a date.
_LEDGER_DATE: str = ""


def _record_step_in_sim_ledger(step: RefreshStep, *, started: str, finished: str, return_code: int) -> None:
    """`#390`. Every non-MLB sim runs inside an odds-refresh step, so this is
    the one place that can see soccer / NBA / WNBA / NHL sims start and finish.
    
    Best-effort by construction: a ledger that can break a refresh is worse than
    no ledger. Every failure path here is swallowed except the blind-spot log.
    """
    try:
        from syndicate.features.shared.sim_run_ledger import classify_step
        from syndicate.features.shared.sim_run_ledger import record_sim_run
        from syndicate.features.shared.sim_run_ledger import step_looks_sim_shaped
    except Exception:
        return
    try:
        classified = classify_step(step.name, list(step.command))
        if classified is None:
            # Not silently dropped: a step that LOOKS like a sim but matched no
            # command pattern is exactly how a newly added sport would go
            # unrecorded, which is the gap `#390` exists to close.
            if step_looks_sim_shaped(step.name):
                print(
                    f"[refresh_odds_sources] SIM_LEDGER_UNCLASSIFIED step={step.name} "
                    f"command={json.dumps(list(step.command))[:200]}",
                    flush=True,
                )
            return
        sport, kind = classified
        record_sim_run(
            sport=sport,
            kind=kind,
            date=str(_LEDGER_DATE or ''),
            run_stamp=f"{step.name}__{started.replace(':', '').replace('-', '')}",
            started_at=started,
            finished_at=finished,
            exit_code=int(return_code),
            state="finished",
            trigger="odds_refresh_step",
            scope=step.name,
            service=str(service_marker('SYNDICATE_SERVICE_NAME') or '') or None,
        )
    except Exception:
        return


# CHILD-STDOUT LINES THAT MUST OUTLIVE THE BLANKING (lane `odds-step-stdout-markers`,
# 2026-10-08). `_compact_step_result` blanks every step's stdout to keep the
# payload small, so a line a child prints for operators is captured and then lost.
# `build_soccer_artifacts.py`'s `SOCCER_CONFIRMED_LINEUPS ... sides_confirmed=X/Y`
# had 0 hits in 3 days of `data/reports/migration_runs`, which left "do confirmed
# lineups ever reach the soccer sim" unmeasurable. Lines containing one of these
# tokens are kept (bounded), re-emitted on stderr as `STEP_MARKER` beside
# `STEP_END` (which does persist, in `odds_refresh.stderr.txt`), and carried as
# `stdout_markers` in the compact step view. An ALLOWLIST, so the payload cannot
# grow with whatever a child happens to print.
#
# `NFL_GAMELINE_QUOTE_SHARD` (lane `nfl-gameline-kickoff-shard`, todo #817,
# 2026-11-16): `fetch_nfl_team_odds_local._append_nfl_team_book_quotes` prints one
# line per NFL lines run -- which shard basis ran (kickoff_central / utc_capture),
# rows per shard date, and how many rows had no kickoff and were left unfiled --
# and one `... FAILED NFL_GAMELINE_QUOTE_SHARD ...` line if the append raised.
# Measured at the 22:31Z 11-16 load: 0 such lines readable on the fleet, so the
# load could only be verified on the shard rows. One line per step, under the caps.
#
# `SMART_SIM_GAME_MODEL_UNFED` (lane `nba-game-model-fed-audit`, todo #821 F0,
# 2026-11-17): the basketball pregame smart-sim prints it once per run when a game's
# team ratings never received the game model (on NBA, every game, until F1). The
# sim runs inside `refresh_nba_oddsapi_props.py`, a child step, so without this the
# line would be emitted and blanked. At most one line per step.
_STEP_STDOUT_MARKERS = ("SOCCER_CONFIRMED_LINEUPS", "NFL_GAMELINE_QUOTE_SHARD", "SMART_SIM_GAME_MODEL_UNFED")
_STEP_MARKER_MAX_LINES = 64
_STEP_MARKER_MAX_CHARS = 300


def _step_stdout_markers(stdout_text: str) -> list[str]:
    markers: list[str] = []
    for line in str(stdout_text or "").splitlines():
        if any(token in line for token in _STEP_STDOUT_MARKERS):
            markers.append(line.strip()[:_STEP_MARKER_MAX_CHARS])
            if len(markers) >= _STEP_MARKER_MAX_LINES:
                break
    return markers


# A CHILD STEP MAY NOT OOM THE FLEET (lane `nba-props-oom`, 2026-11-04).
# refresh_nba_oddsapi_props.py peaked at 6.5-7.7 GB RSS on every 11-04 slate run
# from 12:40Z (20 of 389 runs over the logged window >4 GB; every other child of
# this script <=1.8 GB over 7,859 runs). The fleet is one 15.7 GB WSL VM shared by
# all three roles, so a child that size is one bad slate from the kernel picking
# the refresh-worker as its victim. The cap kills the child's TREE and the step
# fails alone, with a STEP_FAIL status=memory_cap line, instead of the machine
# choosing what dies. Tree RSS, sampled each second: RLIMIT_AS counts reserved
# virtual memory, not what the host loses. SYNDICATE_ODDS_STEP_RSS_CAP_MB sets it;
# 0 or "off" turns it off. Absent means the default, never off.
_STEP_RSS_CAP_DEFAULT_MB = 4096
_STEP_RSS_CAP_POLL_SECONDS = 1.0


def _step_rss_cap_mb() -> int | None:
    raw = str(os.environ.get("SYNDICATE_ODDS_STEP_RSS_CAP_MB") or "").strip().lower()
    if raw in {"0", "off", "false", "no", "none"}:
        return None
    if not raw:
        return _STEP_RSS_CAP_DEFAULT_MB
    try:
        value = int(float(raw))
    except ValueError:
        return _STEP_RSS_CAP_DEFAULT_MB
    return value if value > 0 else None


def _process_tree(pid: int) -> list[Any]:
    if psutil is None:
        return []
    try:
        root = psutil.Process(pid)
        return [root, *root.children(recursive=True)]
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return []


def _process_tree_rss_mb(pid: int) -> float | None:
    if psutil is None:
        return None
    total = 0
    for proc in _process_tree(pid):
        try:
            total += int(proc.memory_info().rss)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return total / (1024.0 * 1024.0)


def _kill_process_tree(pid: int) -> None:
    tree = _process_tree(pid)
    for proc in reversed(tree):  # children first, so nothing is reparented and missed
        try:
            proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue


def _run_step_process(
    command: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    timeout_seconds: float | None,
    cap_mb: int | None,
) -> tuple[subprocess.CompletedProcess, dict[str, Any] | None]:
    """subprocess.run(capture_output=True, text=True, timeout=...) plus the tree-RSS cap.

    Returns (result, breach); breach is None unless the cap killed the tree, and then
    carries the reading that tripped it. TimeoutExpired is raised as subprocess.run does."""
    if cap_mb is None or psutil is None:
        if cap_mb is not None:
            print("STEP_RSS_CAP unavailable reason=psutil_missing", file=sys.stderr, flush=True)
        return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout_seconds), None
    proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    breach: dict[str, Any] = {}
    stop = threading.Event()
    peak = {"rss_mb": 0.0}

    def _watch() -> None:
        while not stop.wait(_STEP_RSS_CAP_POLL_SECONDS):
            rss_mb = _process_tree_rss_mb(proc.pid)
            if rss_mb is None:
                return
            peak["rss_mb"] = max(peak["rss_mb"], rss_mb)
            if cap_mb is not None and rss_mb > cap_mb:
                breach.update({"rss_mb": round(rss_mb, 1), "cap_mb": cap_mb, "pid": proc.pid})
                _kill_process_tree(proc.pid)
                return

    watcher = threading.Thread(target=_watch, name="step-rss-cap", daemon=True) if cap_mb is not None and psutil is not None else None
    if watcher is not None:
        watcher.start()
    try:
        stdout, stderr = proc.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        _kill_process_tree(proc.pid)
        proc.kill()
        # Kept on the exception (as subprocess.run does), so a timed-out step can say
        # which stage it was in (`odds-lane-sport-deadline`).
        exc.stdout, exc.stderr = proc.communicate()
        raise
    finally:
        stop.set()
        if watcher is not None:
            watcher.join(timeout=5)
    result = subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)
    if breach:
        breach["peak_rss_mb"] = round(peak["rss_mb"], 1)
        return result, breach
    return result, None


def _partial_output_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value or "")


def _timed_out_step_result(
    step: RefreshStep,
    exc: subprocess.TimeoutExpired,
    *,
    started: str,
    finished: str,
    runtime_seconds: int | None,
    timeout_seconds: float,
) -> dict[str, Any]:
    """A deadline hit as a FAILED STEP, so the run carries on to the next sport.

    `odds-lane-sport-deadline`: the caller's `continue_on_error` (default True) now
    applies to a timeout exactly as to a non-zero exit. Writes `step.timeout_marker`.
    """
    marker = str(getattr(step, "timeout_marker", "") or "").strip()
    if marker:
        try:
            path = Path(marker)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"step": step.name, "timed_out_at": finished, "timeout_seconds": timeout_seconds}),
                encoding="utf-8",
            )
        except OSError as marker_exc:
            print(f"[refresh_odds_sources] STEP_DEADLINE_MARKER_FAILED step={step.name} error={marker_exc}", flush=True)
    print(
        f"[refresh_odds_sources] STEP_DEADLINE step={step.name} timeout_seconds={timeout_seconds} "
        f"runtime_seconds={runtime_seconds if runtime_seconds is not None else 'unknown'} action=continue "
        f"marker={'written' if marker else 'none'}",
        flush=True,
    )
    return {
        "name": step.name,
        "description": step.description,
        "cwd": str(step.cwd),
        "command": list(step.command),
        "return_code": None,
        "started_at": started,
        "finished_at": finished,
        "stdout": _partial_output_text(getattr(exc, "stdout", None)),
        "stderr": _partial_output_text(getattr(exc, "stderr", None)),
        "ok": False,
        "dry_run": False,
        "status": "timeout",
        "timed_out": True,
        "timeout_seconds": timeout_seconds,
    }


def _run_command(step: RefreshStep, *, dry_run: bool = False) -> dict[str, Any]:
    env = os.environ.copy()
    if step.env_updates:
        env.update({key: value for key, value in step.env_updates.items() if value is not None})
    started = _utc_now()
    timeout_seconds = _effective_step_timeout_seconds(step)
    print(f"PRE_STEP_LOG name={step.name}", file=sys.stderr, flush=True)
    print(f"STEP_START name={step.name} cwd={step.cwd} command={json.dumps(list(step.command))}", file=sys.stderr, flush=True)
    print(f"POST_STEP_LOG name={step.name}", file=sys.stderr, flush=True)
    print(f"[refresh_odds_sources] START step={step.name} cwd={step.cwd}", flush=True)
    _log_memory("step_start", step=step.name, dry_run=bool(dry_run), cwd=str(step.cwd))
    _dump_child_runtime_state(label=f"step_start:{step.name}")
    if dry_run:
        print(f"STEP_END name={step.name} status=dry_run runtime_seconds=0", file=sys.stderr, flush=True)
        print(f"[refresh_odds_sources] END step={step.name} dry_run=true", flush=True)
        _dump_child_runtime_state(label=f"step_end:{step.name}:dry_run")
        _log_memory("step_end_dry_run", step=step.name)
        return {
            "name": step.name,
            "description": step.description,
            "cwd": str(step.cwd),
            "command": list(step.command),
            "return_code": 0,
            "started_at": started,
            "finished_at": started,
            "stdout": "",
            "stderr": "",
            "ok": True,
            "dry_run": True,
        }
    result = None
    memory_breach = None
    rss_cap_mb = _step_rss_cap_mb()
    try:
        log_runtime_memory("before_sport_launch", step=step.name, cwd=str(step.cwd), dry_run=bool(dry_run))
        result, memory_breach = _run_step_process(
            list(step.command),
            cwd=str(step.cwd),
            env=env,
            timeout_seconds=timeout_seconds,
            cap_mb=rss_cap_mb,
        )
    except subprocess.TimeoutExpired as timeout_exc:
        log_runtime_memory("after_sport_launch", step=step.name, cwd=str(step.cwd), status="timeout")
        finished = _utc_now()
        runtime_seconds = _elapsed_seconds(started, finished)
        print(
            f"STEP_FAIL name={step.name} status=timeout runtime_seconds={runtime_seconds if runtime_seconds is not None else 'unknown'} timeout_seconds={timeout_seconds}",
            file=sys.stderr,
            flush=True,
        )
        print(
            f"STEP_END name={step.name} status=timeout runtime_seconds={runtime_seconds if runtime_seconds is not None else 'unknown'} timeout_seconds={timeout_seconds if timeout_seconds is not None else 'none'}",
            file=sys.stderr,
            flush=True,
        )
        print(f"[refresh_odds_sources] FAIL step={step.name} reason=timeout timeout_seconds={timeout_seconds}", flush=True)
        if not _odds_lane_step_deadline_enabled():
            raise
        return _timed_out_step_result(
            step,
            timeout_exc,
            started=started,
            finished=finished,
            runtime_seconds=runtime_seconds,
            timeout_seconds=timeout_seconds,
        )
    finally:
        if result is not None:
            log_runtime_memory(
                "after_sport_launch",
                step=step.name,
                cwd=str(step.cwd),
                return_code=int(result.returncode),
                dry_run=bool(dry_run),
            )

    finished = _utc_now()
    stdout_text = str(result.stdout or "")
    stderr_text = str(result.stderr or "")
    row_counts = {
        **_extract_count_candidates(stdout_text),
        **_extract_count_candidates(stderr_text),
    }
    runtime_seconds = _elapsed_seconds(started, finished)
    # STEP_FAIL was only ever emitted on TIMEOUT, and the line below hardcoded
    # status=ok regardless of the return code -- so a step that exited non-zero
    # announced itself as "ok" and the failure marker was never written at all.
    # Measured 2026-08-08: seven days of refresh-worker logs contained ZERO
    # STEP_FAIL lines while the soccer refresh was exiting return_code=1 every
    # ~45 seconds (contract 20260808_213457, 21:37:56Z onward). That absence was
    # reasonably read by two sessions as "the child's output never reaches
    # Render", which sent the fix at the wrong layer. It reaches Render; there
    # was simply nothing to find.
    step_status = "ok" if result.returncode == 0 else "failed"
    if memory_breach is not None:
        step_status = "memory_cap"
        print(
            f"STEP_FAIL name={step.name} status=memory_cap runtime_seconds={runtime_seconds if runtime_seconds is not None else 'unknown'} "
            f"return_code={result.returncode} tree_rss_mb={memory_breach['rss_mb']} cap_mb={memory_breach['cap_mb']} pid={memory_breach['pid']}",
            file=sys.stderr,
            flush=True,
        )
    elif result.returncode != 0:
        print(
            f"STEP_FAIL name={step.name} status=failed runtime_seconds={runtime_seconds if runtime_seconds is not None else 'unknown'} return_code={result.returncode}",
            file=sys.stderr,
            flush=True,
        )
    print(
        f"STEP_END name={step.name} status={step_status} runtime_seconds={runtime_seconds if runtime_seconds is not None else 'unknown'} return_code={result.returncode} timeout_seconds={timeout_seconds if timeout_seconds is not None else 'none'}",
        file=sys.stderr,
        flush=True,
    )
    stdout_markers = _step_stdout_markers(stdout_text)
    for marker in stdout_markers:
        print(f"STEP_MARKER name={step.name} {marker}", file=sys.stderr, flush=True)
    print(
        f"[refresh_odds_sources] END step={step.name} return_code={result.returncode} timeout_seconds={timeout_seconds if timeout_seconds is not None else 'none'}",
        flush=True,
    )
    _log_memory(
        "step_end",
        step=step.name,
        return_code=int(result.returncode),
        stdout=_object_summary(stdout_text, name="stdout"),
        stderr=_object_summary(stderr_text, name="stderr"),
        row_counts=row_counts or None,
        rows_loaded=_rows_loaded_total(row_counts),
    )
    _dump_child_runtime_state(label=f"step_end:{step.name}:rc={result.returncode}")
    _record_step_in_sim_ledger(step, started=started, finished=finished, return_code=int(result.returncode))
    return {
        "name": step.name,
        "description": step.description,
        "cwd": str(step.cwd),
        "command": list(step.command),
        "return_code": int(result.returncode),
        "started_at": started,
        "finished_at": finished,
        "row_counts": row_counts or None,
        "stdout": stdout_text,
        "stderr": stderr_text,
        "stdout_markers": stdout_markers,
        "memory_cap": memory_breach,
        "ok": result.returncode == 0 and memory_breach is None,
        "dry_run": False,
    }


_FAILED_STEP_STDERR_TAIL_CHARS = 1600

# API KEYS OUT OF FAILURE SUMMARIES (lane `soccer-live-lane-priority`, 2026-10-09).
# A child that fails on an HTTP error prints the request URL, query string and all,
# and that tail is persisted into `odds_refresh.json` and `refresh_job_status.json`
# (`stderr_tail`, `failureSummary.failing_steps[].stderr_tail`). Measured on the
# fleet: the Odds API key in clear in 3 runs (10-01, 10-03, 10-09), 4 occurrences
# each, from a 502 on `soccer_championship_props`.
_SECRET_QUERY_RE = re.compile(r"(?i)\b(api_?key|apikey|access_token|token|key)=([^&\s\"'<>]+)")


def _redact_secrets(text: str) -> str:
    """Mask credential-looking query values (`apiKey=...` -> `apiKey=***`)."""
    return _SECRET_QUERY_RE.sub(lambda m: f"{m.group(1)}=***", str(text or ""))


def _failed_step_stderr_tail(stderr_text: str) -> str:
    """The diagnostic tail, falling back to a raw tail if the helper is absent.

    Deliberately tolerant of the import failing: this module is executed as a
    detached subprocess entrypoint, and a diagnostic helper must never be able
    to turn a step failure into an import failure.
    """
    try:
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        from syndicate.features.shared.refresh_log_tail import diagnostic_tail

        return _redact_secrets(diagnostic_tail(stderr_text, limit=_FAILED_STEP_STDERR_TAIL_CHARS))
    except Exception:
        return _redact_secrets(stderr_text[-_FAILED_STEP_STDERR_TAIL_CHARS:])


def _compact_step_result(step_result: dict[str, Any]) -> None:
    if not isinstance(step_result, dict):
        return
    # Keep a bounded stderr tail on FAILED steps: without it, the emitted JSON
    # is the only surviving record on Render and a failing sport is
    # undiagnosable from artifacts alone.
    #
    # The budget stays 1600 chars -- this rides through the shared keyvalue
    # store, which was at 194MB of a 256MB ceiling when this was written, so
    # widening it is not free. What changed is WHAT fills it: a raw [-1600:]
    # tail of this child's stderr is pure atexit memory dump (measured
    # 2026-08-08: a 2,130,057-char stderr whose last lines were
    # PROCESS_TREE_MEMORY, one of which alone exceeded 3,000 chars). Same cost,
    # and now the window can actually reach the traceback.
    if not bool(step_result.get("ok")) and isinstance(step_result.get("stderr"), str) and step_result["stderr"].strip():
        step_result["stderr_tail"] = _failed_step_stderr_tail(step_result["stderr"])
    # A TIMED-OUT child's last stdout lines name the stage it stalled in (the NHL
    # runner prints one line per stage); its stderr is mostly memory telemetry.
    if step_result.get("timed_out") and isinstance(step_result.get("stdout"), str) and step_result["stdout"].strip():
        step_result["stdout_tail"] = _redact_secrets(step_result["stdout"][-_STEP_TIMEOUT_STDOUT_TAIL_CHARS:])
    if isinstance(step_result.get("stdout"), str):
        step_result["stdout"] = ""
    if isinstance(step_result.get("stderr"), str):
        step_result["stderr"] = ""


def _compact_step_result_view(step_result: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(step_result, dict):
        return None
    compact = {
        "name": step_result.get("name"),
        "return_code": step_result.get("return_code"),
        "ok": bool(step_result.get("ok")),
        "dry_run": bool(step_result.get("dry_run")),
        "started_at": step_result.get("started_at"),
        "finished_at": step_result.get("finished_at"),
    }
    # command/cwd are kept despite this being the "compact" view. Dropping them
    # left build_refresh_plan -- whose entire purpose is to report what WOULD
    # run -- describing steps by name only, and made 22 tests in
    # tests/test_ops.py fail against a contract the code had quietly stopped
    # honouring. They also cost almost nothing here: the bulky fields
    # (stdout/stderr) are already blanked by the caller above, so a command
    # list is a few hundred bytes against payloads this exists to keep small.
    #
    # Operationally this is the field you want first when a refresh
    # misbehaves -- which sport ran which script with which flags -- and
    # recovering it otherwise means grepping worker logs for STEP_START.
    if step_result.get("command"):
        compact["command"] = list(step_result.get("command") or [])
    if step_result.get("cwd"):
        compact["cwd"] = step_result.get("cwd")
    if not bool(step_result.get("ok")):
        stderr_tail = step_result.get("stderr_tail")
        if not (isinstance(stderr_tail, str) and stderr_tail.strip()):
            raw_stderr = step_result.get("stderr")
            if isinstance(raw_stderr, str) and raw_stderr.strip():
                stderr_tail = raw_stderr[-_FAILED_STEP_STDERR_TAIL_CHARS:]
        if isinstance(stderr_tail, str) and stderr_tail.strip():
            compact["stderr_tail"] = _redact_secrets(stderr_tail)
    if step_result.get("timed_out"):
        compact["status"] = "timeout"
        compact["timed_out"] = True
        compact["timeout_seconds"] = step_result.get("timeout_seconds")
        if isinstance(step_result.get("stdout_tail"), str) and step_result["stdout_tail"].strip():
            compact["stdout_tail"] = step_result["stdout_tail"]
    row_counts = step_result.get("row_counts")
    if isinstance(row_counts, dict) and row_counts:
        compact["row_counts"] = row_counts
    stdout_markers = step_result.get("stdout_markers")
    if isinstance(stdout_markers, list) and stdout_markers:
        # `odds-step-stdout-markers`: already bounded at capture (`_step_stdout_markers`).
        compact["stdout_markers"] = list(stdout_markers)
    rows_loaded = _step_rows_loaded(step_result)
    if rows_loaded is not None:
        compact["rows_loaded"] = rows_loaded
    if step_result.get("description"):
        compact["description"] = step_result.get("description")
    return compact


def _compact_artifact_paths(value: Any) -> list[str]:
    compact: list[str] = []
    seen: set[str] = set()
    if isinstance(value, (list, tuple, set)):
        for item in value:
            path_text = str(item or "").strip()
            if not path_text or path_text in seen:
                continue
            seen.add(path_text)
            compact.append(path_text)
    return compact


def _compact_sport_result(sport_result: dict[str, Any]) -> dict[str, Any]:
    artifact_paths = _compact_artifact_paths(sport_result.get("artifact_paths"))
    refresh_steps = sport_result.get("refresh_steps") if isinstance(sport_result.get("refresh_steps"), list) else []
    compact_refresh_steps = [item for item in (_compact_step_result_view(step) for step in refresh_steps) if isinstance(item, dict)]

    compact_generation: dict[str, Any] = {}
    generation = sport_result.get("generation") if isinstance(sport_result.get("generation"), dict) else {}
    if isinstance(generation, dict):
        for key in ("kind", "source_dependency", "hosted_safe", "source_repo"):
            if key in generation:
                compact_generation[key] = generation.get(key)
    compact_generation["steps"] = compact_refresh_steps
    post_refresh = sport_result.get("post_refresh")
    if isinstance(post_refresh, dict):
        compact_post_refresh = {
            "name": post_refresh.get("name"),
            "ok": bool(post_refresh.get("ok")),
            "dry_run": bool(post_refresh.get("dry_run")),
            "return_code": post_refresh.get("return_code"),
        }
        if post_refresh.get("meta"):
            compact_post_refresh["meta"] = post_refresh.get("meta")
        compact_generation["post_refresh"] = compact_post_refresh
    ingestion = sport_result.get("ingestion") if isinstance(sport_result.get("ingestion"), dict) else None
    compact_ingestion: dict[str, Any] | None = None
    if isinstance(ingestion, dict):
        compact_ingestion = {}
        for key in ("kind", "source_dependency", "hosted_safe", "contract"):
            if key in ingestion:
                compact_ingestion[key] = ingestion.get(key)
        if ingestion.get("step"):
            compact_ingestion["step"] = _compact_step_result_view(ingestion.get("step"))

    mirror = sport_result.get("mirror")
    compact_mirror = _compact_step_result_view(mirror if isinstance(mirror, dict) else None)
    sport_manifest = sport_result.get("sport_manifest") if isinstance(sport_result.get("sport_manifest"), dict) else None
    compact_manifest = None
    if isinstance(sport_manifest, dict):
        compact_manifest = {
            "path": sport_manifest.get("path"),
            "artifact_count": len(artifact_paths),
        }

    compact_result: dict[str, Any] = {
        "sport": sport_result.get("sport"),
        "source_repo": sport_result.get("source_repo"),
        "source_root_origin": sport_result.get("source_root_origin"),
        "source_root_exists": bool(sport_result.get("source_root_exists")),
        "source_root_env_var": sport_result.get("source_root_env_var"),
        "notes": sport_result.get("notes"),
        "generation_mode": sport_result.get("generation_mode"),
        "ingestion_mode": sport_result.get("ingestion_mode"),
        "ok": bool(sport_result.get("ok")),
        "artifact_paths": artifact_paths,
        "refresh_steps": compact_refresh_steps,
        "generation": compact_generation,
        "mirror": compact_mirror,
    }
    for key in ("error", "warning", "warnings", "required_artifact_failures", "optional_artifact_failures"):
        if key in sport_result and sport_result.get(key) is not None:
            compact_result[key] = sport_result.get(key)
    if compact_ingestion is not None:
        compact_result["ingestion"] = compact_ingestion
    if compact_manifest is not None:
        compact_result["sport_manifest"] = compact_manifest
    if sport_result.get("post_refresh") is not None:
        compact_result["post_refresh"] = _compact_step_result_view(sport_result.get("post_refresh"))
    if sport_result.get("rows_loaded") is not None:
        compact_result["rows_loaded"] = sport_result.get("rows_loaded")
    return compact_result


def _finalize_sport_result(sport_result: dict[str, Any]) -> dict[str, Any]:
    compacted_sport_result = _compact_sport_result(sport_result)
    sport_result.clear()
    sport_result.update(compacted_sport_result)
    del compacted_sport_result
    gc.collect()
    return sport_result


def _sync_post_refresh_tracking_step(*, sport: str, source_root: Path, date_str: str, dry_run: bool = False) -> dict[str, Any]:
    started = _utc_now()
    if dry_run:
        return {
            "name": f"{sport}_post_refresh_tracking_sync",
            "description": "Persist Syndicate-owned post-refresh tracking artifacts.",
            "cwd": str(source_root),
            "command": [],
            "return_code": 0,
            "started_at": started,
            "finished_at": started,
            "stdout": "",
            "stderr": "",
            "ok": True,
            "dry_run": True,
            "meta": {
                "ok": True,
                "skipped": False,
                "reason": None,
                "sport": sport,
                "date": date_str,
            },
        }
    try:
        meta = sync_sport_post_refresh_tracking(sport=sport, source_root=source_root, date_str=date_str)
        finished = _utc_now()
        return {
            "name": f"{sport}_post_refresh_tracking_sync",
            "description": "Persist Syndicate-owned post-refresh tracking artifacts.",
            "cwd": str(source_root),
            "command": [],
            "return_code": 0 if bool(meta.get("ok")) else 1,
            "started_at": started,
            "finished_at": finished,
            "stdout": "",
            "stderr": "" if bool(meta.get("ok")) else str(meta.get("error") or "post refresh tracking sync failed"),
            "ok": bool(meta.get("ok")),
            "dry_run": False,
            "meta": meta,
        }
    except Exception as exc:
        finished = _utc_now()
        return {
            "name": f"{sport}_post_refresh_tracking_sync",
            "description": "Persist Syndicate-owned post-refresh tracking artifacts.",
            "cwd": str(source_root),
            "command": [],
            "return_code": 1,
            "started_at": started,
            "finished_at": finished,
            "stdout": "",
            "stderr": f"{type(exc).__name__}: {exc}",
            "ok": False,
            "dry_run": False,
            "meta": {"ok": False, "sport": sport, "date": date_str, "error": f"{type(exc).__name__}: {exc}"},
        }


def _sport_artifact_paths(sport_result: dict[str, Any]) -> list[str]:
    explicit_paths = sport_result.get("artifact_paths") if isinstance(sport_result, dict) else None
    if isinstance(explicit_paths, (list, tuple, set)):
        compact_paths = _compact_artifact_paths(explicit_paths)
        if compact_paths:
            return compact_paths

    paths: list[str] = []
    seen: set[str] = set()

    def add_path(value: Any) -> None:
        path_text = str(value or "").strip()
        if not path_text or path_text in seen:
            return
        seen.add(path_text)
        paths.append(path_text)

    def walk_json_text(value: Any) -> None:
        if not isinstance(value, str):
            return
        text = value.strip()
        if not text or text[0] not in "[{":
            return
        try:
            parsed = json.loads(text)
        except Exception:
            return
        walk(parsed)

    def walk(value: Any, key_name: str = "") -> None:
        if isinstance(value, dict):
            for nested_key, nested_value in value.items():
                nested_key_text = str(nested_key or "").strip().lower()
                if nested_key_text in {
                    "path",
                    "manifest_path",
                    "latest_path",
                    "run_summary_path",
                    "stdout_path",
                    "stderr_path",
                    "output_path",
                    "source_manifest",
                    "artifact_root",
                    "source_root",
                    "cwd",
                }:
                    add_path(nested_value)
                    walk_json_text(nested_value)
                elif nested_key_text == "artifact_bundle_files" and isinstance(nested_value, dict):
                    for bundle_value in nested_value.values():
                        if isinstance(bundle_value, list):
                            for item in bundle_value:
                                add_path(item)
                        elif isinstance(bundle_value, str):
                            add_path(bundle_value)
                elif nested_key_text in {"artifact_paths", "updated_files", "signal_paths"} and isinstance(nested_value, list):
                    for item in nested_value:
                        add_path(item)
                walk(nested_value, nested_key_text)
        elif isinstance(value, list):
            for item in value:
                walk(item, key_name)
        elif key_name == "stdout":
            walk_json_text(value)
        elif isinstance(value, str) and (
            key_name in {"output", "file", "manifest", "artifact", "path"} or key_name.endswith("_path") or key_name.endswith("_paths")
        ):
            add_path(value)

    walk(sport_result)
    return paths


def _sport_refresh_contract() -> dict[str, list[str]]:
    return {
        "required": list(_SPORT_REFRESH_REQUIRED_ARTIFACTS),
        "optional": list(_SPORT_REFRESH_OPTIONAL_ARTIFACTS),
    }


def _sport_refresh_failure_lists(sport_result: dict[str, Any]) -> tuple[list[str], list[str]]:
    required_failures: list[str] = []
    optional_failures: list[str] = []

    for field in ("required_artifact_failures", "requiredFailures"):
        values = sport_result.get(field)
        if isinstance(values, list):
            for value in values:
                text = str(value or "").strip()
                if text and text not in required_failures:
                    required_failures.append(text)

    for field in ("optional_artifact_failures", "optionalFailures"):
        values = sport_result.get(field)
        if isinstance(values, list):
            for value in values:
                text = str(value or "").strip()
                if text and text not in optional_failures:
                    optional_failures.append(text)

    warning = str(sport_result.get("warning") or "").strip()
    if warning and warning not in optional_failures:
        optional_failures.append(warning)

    warnings = sport_result.get("warnings") if isinstance(sport_result.get("warnings"), list) else []
    for value in warnings:
        text = str(value or "").strip()
        if text and text not in optional_failures:
            optional_failures.append(text)

    error = str(sport_result.get("error") or "").strip()
    if not required_failures:
        if error:
            required_failures.append(error)
        elif not bool(sport_result.get("ok")):
            sport_name = str(sport_result.get("sport") or "sport").strip() or "sport"
            required_failures.append(f"{sport_name} required artifact failure")

    return required_failures, optional_failures


def _sport_control_plane_metadata(sport_result: dict[str, Any], *, date: str, phase: str, execution_mode: str, refresh_mode: str) -> dict[str, Any]:
    artifact_paths = _sport_artifact_paths(sport_result)
    required_artifact_failures, optional_artifact_failures = _sport_refresh_failure_lists(sport_result)
    return {
        "date": date,
        "phase": phase,
        "execution_mode": execution_mode,
        "refresh_mode": refresh_mode,
        "refresh_contract": _sport_refresh_contract(),
        "required_artifact_failures": required_artifact_failures,
        "optional_artifact_failures": optional_artifact_failures,
        "ok": bool(sport_result.get("ok")),
        "post_refresh_ok": bool((sport_result.get("post_refresh") or {}).get("ok")) if isinstance(sport_result.get("post_refresh"), dict) else None,
        "mirror_ok": bool((sport_result.get("mirror") or {}).get("ok")) if isinstance(sport_result.get("mirror"), dict) else None,
        "odds_control_plane": {
            "source_precedence": ["shared_history", "artifact_history", "tracking_history"],
            "artifact_paths": artifact_paths,
            "has_post_refresh": bool(sport_result.get("post_refresh")),
        },
    }


def _validate_source_root(spec: SportSpec) -> str | None:
    resolution = _source_root_resolution(spec)
    source_root = resolution["root"] if isinstance(resolution.get("root"), Path) else Path(str(resolution.get("root_text") or ""))
    if bool(resolution.get("exists")):
        return None
    render_data_root = str(resolution.get("render_data_root") or "").strip()
    origin = str(resolution.get("origin") or "workspace_repo").strip()
    if render_data_root and origin == "render_data_root":
        return (
            f"Render data disk is missing the expected {spec.slug} source root: {source_root}. "
            f"Verify the mounted disk at {render_data_root} contains {source_root.name} before launching refresh."
        )
    if origin == "sport_env_override":
        return f"Source root override not found for {spec.slug}: {source_root}."
    if spec.slug == "mlb":
        return f"Local MLB bundle root not found: {source_root}."
    if spec.slug in {"nba", "wnba"}:
        return f"Local {spec.slug.upper()} source root not found: {source_root}."
    env_var = str(resolution.get("source_root_env_var") or _source_root_env_var(spec.slug))
    return (
        f"Source repo root not found for {spec.slug}: {source_root}. "
        f"Set {env_var} to an absolute path for this sport or use --execution-mode ingest / --mirror-only."
    )


def _step_requires_source_root(step: RefreshStep) -> bool:
    return any(str(part) == "--source-root" for part in step.command)


_FORCE_REFRESH_CAPABLE_SCRIPT_NAMES = {
    "refresh_nba_oddsapi_props.py",
    "refresh_wnba_oddsapi_props.py",
}

# Only refresh_wnba_oddsapi_props.py accepts --only-matchups today (Phase 1
# of the single-game sim scoping initiative -- WNBA went first since it's
# architecturally closest to ready; other sports don't define this flag and
# would error on an unrecognized argument).
_ONLY_MATCHUPS_CAPABLE_SCRIPT_NAMES = {
    "refresh_wnba_oddsapi_props.py",
}


def _step_command_with_mode(step: RefreshStep, mode: str, *, force_refresh: bool = False, only_matchups: str = "",
                            in_play_only: bool = False) -> tuple[str, ...]:
    normalized_mode = str(mode or "full").strip().lower() or "full"
    command = list(step.command)
    if normalized_mode != "full":
        refresh_script_names = {
            "refresh_mlb_oddsapi.py",
            "refresh_nba_oddsapi_props.py",
            "refresh_wnba_oddsapi_props.py",
            "refresh_nhl_oddsapi.py",
            "refresh_nfl_oddsapi.py",
            "refresh_ncaaf_oddsapi.py",
        }
        if any(str(part).endswith(tuple(refresh_script_names)) for part in command):
            command.extend(["--mode", normalized_mode])
    # Only WNBA/NBA's refresh scripts accept --force-refresh today; other sports'
    # scripts don't define the flag and would error on an unrecognized argument.
    if force_refresh and any(str(part).endswith(tuple(_FORCE_REFRESH_CAPABLE_SCRIPT_NAMES)) for part in command):
        command.append("--force-refresh")
    # Gated behind force_refresh too: without --force-refresh, refresh_wnba_
    # oddsapi_props.py's own cache-reuse gate skips the predictions run
    # entirely before --only-matchups would ever matter.
    normalized_only_matchups = str(only_matchups or "").strip()
    if force_refresh and normalized_only_matchups and any(str(part).endswith(tuple(_ONLY_MATCHUPS_CAPABLE_SCRIPT_NAMES)) for part in command):
        command.extend(["--only-matchups", normalized_only_matchups])
    # IN-PLAY ONLY (lane `nba-inplay-only-pulls`, 2026-10-21): gated behind force_refresh like the flags above -- an
    # unforced run reuses the cached snapshot before any fetch -- and switched on only by `_in_play_only_scope`.
    if force_refresh and in_play_only and any(
        str(part).endswith(("refresh_nba_oddsapi_props.py", "refresh_ncaab_odds_history.py")) for part in command
    ):
        command.append("--in-play-only")
    return tuple(command)


def _in_play_only_scope(args: argparse.Namespace, sport: str) -> bool:
    """The forced NBA LIVE-phase run -- exactly the live-odds-worker's NBA in-play lane (`_launch_autorun_nba_live_
    refresh`: sports=nba, phase=live, force_refresh, force_refresh_sports=nba). The shared live sweep is unforced and
    a pregame or `all` run is never in-play only. SYNDICATE_NBA_IN_PLAY_ONLY=0 turns it off."""
    # NCAAB joins 2026-11-02 (lane `ncaab-board-slate`, user "Build it now"): the same forced live-phase run, launched
    # by `ncaab/inplay_lane.py`. SYNDICATE_NCAAB_IN_PLAY_ONLY=0 turns NCAAB's off without touching NBA's.
    off_switch = {"nba": "SYNDICATE_NBA_IN_PLAY_ONLY", "ncaab": "SYNDICATE_NCAAB_IN_PLAY_ONLY",
                  "wncaab": "SYNDICATE_WNCAAB_IN_PLAY_ONLY"}.get(sport)
    if off_switch is None:
        return False
    if str(os.environ.get(off_switch) or "").strip().lower() in {"0", "false", "no", "off"}:
        return False
    return (str(getattr(args, "phase", "") or "").strip().lower() == "live"
            and _sport_force_refresh_scope(args, sport))


def _mirror_command(script_name: str, *, date: str, sport: str | None = None, mirror_only: bool = False) -> RefreshStep:
    command = [_powershell(), "-ExecutionPolicy", "Bypass", "-File", str(REPO_ROOT / "scripts" / script_name)]
    if script_name not in {"refresh_nfl_source_mirror.ps1", "refresh_ncaaf_source_mirror.ps1"}:
        command.extend(["-Date", date])
    if sport == "mlb":
        artifact_root = str(os.environ.get("SYNDICATE_ARTIFACT_ROOT_MLB") or "").strip()
        if (not artifact_root) and (not mirror_only):
            artifact_root = str(_local_source_artifact_root("mlb"))
        if artifact_root:
            command.extend(["-SourceArtifactRoot", artifact_root])
    if sport == "nba":
        artifact_root = str(os.environ.get("SYNDICATE_ARTIFACT_ROOT_NBA") or "").strip()
        if (not artifact_root) and (not mirror_only):
            artifact_root = str(_local_source_artifact_root("nba"))
        if artifact_root:
            command.extend(["-SourceArtifactRoot", artifact_root])
    if sport == "nhl":
        artifact_root = str(os.environ.get("SYNDICATE_ARTIFACT_ROOT_NHL") or "").strip()
        if (not artifact_root) and (not mirror_only):
            artifact_root = str(_local_source_artifact_root("nhl"))
        if artifact_root:
            command.extend(["-SourceArtifactRoot", artifact_root])
    if sport == "nfl":
        artifact_root = str(os.environ.get("SYNDICATE_ARTIFACT_ROOT_NFL") or "").strip()
        if (not artifact_root) and (not mirror_only):
            artifact_root = str(_local_source_artifact_root("nfl"))
        if artifact_root:
            command.extend(["-SourceArtifactRoot", artifact_root])
    if sport == "ncaaf":
        artifact_root = str(os.environ.get("SYNDICATE_ARTIFACT_ROOT_NCAAF") or "").strip()
        if (not artifact_root) and (not mirror_only):
            artifact_root = str(_local_source_artifact_root("ncaaf"))
        if artifact_root:
            command.extend(["-SourceArtifactRoot", artifact_root])
    if sport == "wnba":
        artifact_root = str(os.environ.get("SYNDICATE_ARTIFACT_ROOT_WNBA") or "").strip()
        if (not artifact_root) and (not mirror_only):
            artifact_root = str(_local_source_artifact_root("wnba"))
        if artifact_root:
            command.extend(["-SourceArtifactRoot", artifact_root])
    if mirror_only and sport == "ncaab":
        command.append("-UseExistingRawOutputs")
    if mirror_only and sport == "mlb":
        command.append("-UseExistingMirrorArtifacts")
    if mirror_only and sport == "nba":
        command.append("-UseExistingMirrorArtifacts")
    if mirror_only and sport == "nhl":
        command.append("-UseExistingMirrorArtifacts")
    if mirror_only and sport == "nfl":
        command.append("-UseExistingMirrorArtifacts")
    if mirror_only and sport == "ncaaf":
        command.append("-UseExistingMirrorArtifacts")
    if mirror_only and sport == "wnba":
        command.append("-UseExistingMirrorArtifacts")
    return RefreshStep(
        name=script_name.replace(".ps1", ""),
        phases=("pregame", "live", "all"),
        cwd=REPO_ROOT,
        command=tuple(command),
        description="Mirror refreshed source artifacts into Syndicate.",
    )


def _hosted_source_mode_writes_directly(*, spec: SportSpec, execution_mode: str, mirror_only: bool) -> bool:
    if mirror_only or execution_mode != "source":
        return False
    if spec.slug == "soccer":
        # Soccer has no vendored source repo to mirror in any environment --
        # build_soccer_*.py scripts always write directly to --out-root.
        return True
    if not str(os.environ.get("SYNDICATE_DATA_ROOT") or "").strip():
        return False
    return spec.slug in {"mlb", "nba", "nhl", "nfl", "wnba", "ncaaf"}


def _filter_steps(steps: Sequence[RefreshStep], phase: str, mode: str | None = None) -> list[RefreshStep]:
    """Steps that belong in THIS launch, by phase and then by mode.

    `mode=None` skips the mode filter entirely, so every existing caller keeps
    exactly the behaviour it had. A step with `modes=None` runs in every mode --
    see `RefreshStep.modes` for why a step would ever opt out of one.

    `phase == "all"` deliberately still respects `modes`: "run every phase" is a
    statement about WHEN, and mode is a statement about HOW MUCH. Conflating
    them would make `--phase all --mode fast` silently run the expensive half.
    """
    kept = list(steps) if phase == "all" else [step for step in steps if phase in step.phases]
    if mode is None:
        return kept
    normalized = str(mode or "").strip().lower()
    return [step for step in kept if step.modes is None or normalized in step.modes]


def _publish_sport_manifest_threadsafe(*, sport: str, artifact_paths: list[str], metadata: dict[str, Any]) -> dict[str, Any]:
    with _PUBLISH_MANIFEST_LOCK:
        return publish_sport_manifest(
            sport=sport,
            artifact_paths=artifact_paths,
            metadata=metadata,
        )


def _sport_force_refresh_scope(args: argparse.Namespace, sport: str) -> bool:
    # An NBA-only injury/lineup change was forcing WNBA's --force-refresh too
    # (and vice versa) when both were in the same --sports launch, since
    # force_refresh applied uniformly to every force-refresh-capable sport.
    # --force-refresh-sports narrows that; leaving it unset preserves the
    # original "applies to every sport" behavior exactly.
    if not bool(getattr(args, "force_refresh", False)):
        return False
    scoped_raw = str(getattr(args, "force_refresh_sports", "") or "").strip()
    if not scoped_raw:
        return True
    scoped_sports = {piece.strip().lower() for piece in scoped_raw.split(",") if piece.strip()}
    return sport.strip().lower() in scoped_sports


def _launch_step(args: argparse.Namespace, sport: str, step: RefreshStep, refresh_mode: str) -> RefreshStep:
    """The step as it is launched: the mode flags added, and (switch on) the sport's
    own deadline folded into the step's. Every per-step field must be carried here --
    this used to rebuild the step from six named fields and silently dropped the rest."""
    timeout_seconds = step.timeout_seconds
    sport_timeout = _sport_step_timeout_seconds(sport) if _odds_lane_step_deadline_enabled() else None
    if sport_timeout is not None:
        timeout_seconds = sport_timeout if timeout_seconds is None else min(float(timeout_seconds), sport_timeout)
    return replace(
        step,
        command=_step_command_with_mode(
            step,
            refresh_mode,
            force_refresh=_sport_force_refresh_scope(args, sport),
            only_matchups=(str(getattr(args, "wnba_only_matchups", "") or "").strip() if sport == "wnba" else ""),
            in_play_only=_in_play_only_scope(args, sport),
        ),
        timeout_seconds=timeout_seconds,
    )


def _run_deferred_steps(
    args: argparse.Namespace,
    deferred: list[tuple[str, RefreshStep]],
    results_by_sport: dict[str, dict[str, Any]],
    execution_mode: str,
) -> bool:
    """Run the steps `_run_sport_refresh` deferred, after every sport's own turn.

    Each result joins its sport's `refresh_steps`; a failure (a deadline hit included)
    marks the sport failed. A success republishes the sport manifest with the step's
    artifacts, as the inline step would have. Returns True when any deferred step failed.
    """
    refresh_mode = str(getattr(args, "mode", "full") or "full").strip().lower() or "full"
    any_failure = False
    for sport, step in deferred:
        sport_result = results_by_sport.get(sport)
        if not isinstance(sport_result, dict):
            print(f"[refresh_odds_sources] DEFERRED_SKIP step={step.name} sport={sport} reason=no_sport_result", flush=True)
            continue
        print(f"[refresh_odds_sources] DEFERRED_START step={step.name} sport={sport}", flush=True)
        step_result = _run_command(_launch_step(args, sport, step, refresh_mode), dry_run=bool(args.dry_run))
        new_paths = _sport_artifact_paths(step_result)
        _compact_step_result(step_result)
        view = _compact_step_result_view(step_result)
        steps_list = sport_result.setdefault("refresh_steps", [])
        steps_list.append(view)
        generation = sport_result.get("generation")
        if isinstance(generation, dict) and isinstance(generation.get("steps"), list) and generation["steps"] is not steps_list:
            generation["steps"].append(view)
        artifact_paths = sport_result.setdefault("artifact_paths", [])
        for path in new_paths:
            if path not in artifact_paths:
                artifact_paths.append(path)
        if step_result.get("ok"):
            if not args.dry_run:
                published = _publish_sport_manifest_threadsafe(
                    sport=REGISTRY[sport].slug,
                    artifact_paths=list(artifact_paths),
                    metadata=_sport_control_plane_metadata(
                        sport_result,
                        date=args.date,
                        phase=args.phase,
                        execution_mode=execution_mode,
                        refresh_mode=refresh_mode,
                    ),
                )
                if isinstance(published, dict):
                    sport_result["sport_manifest"] = {"path": published.get("path"), "artifact_count": len(artifact_paths)}
        else:
            sport_result["ok"] = False
            any_failure = True
        print(
            f"[refresh_odds_sources] DEFERRED_END step={step.name} sport={sport} ok={bool(step_result.get('ok'))} "
            f"timed_out={bool(step_result.get('timed_out'))}",
            flush=True,
        )
    return any_failure


def _run_sport_refresh(
    args: argparse.Namespace,
    sport: str,
    execution_mode: str,
    deferred_out: list[tuple[str, RefreshStep]] | None = None,
) -> dict[str, Any]:
    spec = REGISTRY[sport]
    refresh_mode = str(getattr(args, "mode", "full") or "full").strip().lower() or "full"
    source_root_resolution = _source_root_resolution(spec)
    source_root = source_root_resolution["root"] if isinstance(source_root_resolution.get("root"), Path) else Path(str(source_root_resolution.get("root_text") or ""))

    generation_mode = "source_repo"
    if execution_mode == "source" and spec.slug == "mlb":
        generation_mode = "local_artifact_bundle"
    if execution_mode == "source" and spec.slug in {"ncaaf", "nhl", "nba", "wnba", "soccer"}:
        generation_mode = "local_artifact_bundle"
    elif execution_mode == "source" and spec.slug in {"ncaab", "wncaab"}:
        generation_mode = "local_raw_outputs"

    sport_result: dict[str, Any] = {
        "sport": sport,
        "source_repo": str(source_root),
        "source_root_origin": str(source_root_resolution.get("origin") or "unknown"),
        "source_root_exists": bool(source_root.exists()),
        "source_root_env_var": _source_root_env_var(spec.slug),
        "notes": spec.notes,
        "generation_mode": generation_mode if execution_mode == "source" else "none",
        "ingestion_mode": None if args.skip_mirror else "mirror_script",
        "generation": _generation_payload(spec, execution_mode=execution_mode, source_root=source_root),
        "ingestion": _ingestion_payload(spec, skip_mirror=bool(args.skip_mirror), execution_mode=execution_mode),
        "artifact_paths": [],
        "refresh_steps": [],
        "mirror": None,
        "ok": True,
    }
    sport_start_memory = _phase_memory_snapshot()
    _log_memory(
        "sport_start",
        sport=sport,
        execution_mode=execution_mode,
        generation_mode=generation_mode,
        rows_loaded=0,
        refresh_steps=_object_summary(sport_result["refresh_steps"], name="refresh_steps"),
        generation_steps=_object_summary(sport_result["generation"]["steps"], name="generation_steps"),
        same_object=bool(sport_result["refresh_steps"] is sport_result["generation"]["steps"]),
        before=sport_start_memory,
        after=sport_start_memory,
    )

    refresh_steps = [] if execution_mode == "ingest" else _filter_steps(spec.step_builder(args), args.phase, refresh_mode)
    if refresh_steps and any(_step_requires_source_root(step) for step in refresh_steps):
        source_error = _validate_source_root(spec)
        if source_error is not None:
            sport_result["ok"] = False
            sport_result["error"] = source_error
            _log_memory(
                f"{sport}_refresh",
                sport=sport,
                rows_loaded=_sport_rows_loaded(sport_result),
                refresh_steps=_object_summary(sport_result["refresh_steps"], name="refresh_steps"),
                generation_steps=_object_summary(sport_result["generation"]["steps"], name="generation_steps"),
                same_object=bool(sport_result["refresh_steps"] is sport_result["generation"]["steps"]),
                error=source_error,
                before=sport_start_memory,
                after=_phase_memory_snapshot(),
            )
            return _finalize_sport_result(sport_result)

    for step in refresh_steps:
        if deferred_out is not None and step.deferred:
            deferred_out.append((sport, step))
            print(f"[refresh_odds_sources] DEFER step={step.name} sport={sport} until=after_every_sport", flush=True)
            continue
        step_result = _run_command(_launch_step(args, sport, step, refresh_mode), dry_run=bool(args.dry_run))
        sport_result["refresh_steps"].append(step_result)
        sport_result["generation"]["steps"].append(step_result)
        for artifact_path in _sport_artifact_paths(step_result):
            if artifact_path not in sport_result["artifact_paths"]:
                sport_result["artifact_paths"].append(artifact_path)
        _log_memory(
            "sport_step_appended",
            sport=sport,
            step=step.name,
            step_result_id=id(step_result),
            refresh_steps_len=len(sport_result["refresh_steps"]),
            generation_steps_len=len(sport_result["generation"]["steps"]),
            same_object=bool(sport_result["refresh_steps"][-1] is sport_result["generation"]["steps"][-1]),
            step_payload=_object_summary(step_result, name="step_result"),
            rows_loaded=_step_rows_loaded(step_result),
        )
        _log_memory("sport_step_post_append_before_compact", sport=sport, step=step.name)
        _compact_step_result(step_result)
        _log_memory("sport_step_post_append_after_compact", sport=sport, step=step.name)
        _log_memory("sport_step_post_append_before_step_ok_check", sport=sport, step=step.name, step_ok=bool(step_result.get("ok")))
        if not step_result["ok"]:
            _log_memory("sport_step_post_append_enter_failed_step_branch", sport=sport, step=step.name)
            sport_result["ok"] = False
            _log_memory("sport_step_post_append_after_mark_failed", sport=sport, step=step.name, sport_ok=bool(sport_result.get("ok")))
            if not args.continue_on_error:
                _log_memory("sport_step_post_append_before_failed_finalize", sport=sport, step=step.name)
                _log_memory(
                    f"{sport}_refresh",
                    sport=sport,
                    rows_loaded=_sport_rows_loaded(sport_result),
                    refresh_steps=_object_summary(sport_result["refresh_steps"], name="refresh_steps"),
                    generation_steps=_object_summary(sport_result["generation"]["steps"], name="generation_steps"),
                    same_object=bool(sport_result["refresh_steps"] is sport_result["generation"]["steps"]),
                    failed_step=step.name,
                    before=sport_start_memory,
                    after=_phase_memory_snapshot(),
                )
                return _finalize_sport_result(sport_result)
            _log_memory("sport_step_post_append_after_failed_branch", sport=sport, step=step.name)

    _log_memory("sport_step_post_append_before_fast_check", sport=sport, refresh_mode=refresh_mode)
    if refresh_mode == "fast":
        _log_memory("sport_step_post_append_enter_fast_branch", sport=sport, refresh_mode=refresh_mode)
        _log_memory("sport_step_post_append_before_publish_manifest", sport=sport, refresh_mode=refresh_mode)
        published_manifest = _publish_sport_manifest_threadsafe(
            sport=spec.slug,
            artifact_paths=_sport_artifact_paths(sport_result),
            metadata=_sport_control_plane_metadata(
                sport_result,
                date=args.date,
                phase=args.phase,
                execution_mode=execution_mode,
                refresh_mode=refresh_mode,
            ),
        )
        _log_memory("sport_step_post_append_after_publish_manifest", sport=sport, refresh_mode=refresh_mode, manifest=_object_summary(published_manifest, name="sport_manifest"))
        sport_result["sport_manifest"] = published_manifest
        _log_memory("sport_step_post_append_after_sport_manifest_set", sport=sport, refresh_mode=refresh_mode)
        _log_memory("sport_fast_publish", sport=sport, manifest=_object_summary(published_manifest, name="sport_manifest"))
        _log_memory(
            f"{sport}_refresh",
            sport=sport,
            rows_loaded=_sport_rows_loaded(sport_result),
            refresh_steps=_object_summary(sport_result["refresh_steps"], name="refresh_steps"),
            generation_steps=_object_summary(sport_result["generation"]["steps"], name="generation_steps"),
            same_object=bool(sport_result["refresh_steps"] is sport_result["generation"]["steps"]),
            before=sport_start_memory,
            after=_phase_memory_snapshot(),
        )
        _log_memory("sport_step_post_append_before_fast_finalize", sport=sport, refresh_mode=refresh_mode)
        return _finalize_sport_result(sport_result)

    # Was `and sport_result["ok"]` -- a single AND across EVERY step of the
    # whole sport, including ones that have nothing to do with odds_history
    # at all. For soccer specifically, refresh_steps is a flat list spanning
    # every league's odds/props/picks/artifacts tasks, one entry per
    # (league, task): a single unrelated league's fixture-artifact-build
    # step failing (confirmed live 2026-08-05: an ESPN 403 on
    # primeira_liga/eredivisie's fixture fetch, since fixed, see
    # espn_lineups.py) set sport_result["ok"] = False for the ENTIRE sport,
    # which silently skipped the odds_history sync for every league
    # including MLS -- whose own odds/props steps had already succeeded and
    # written genuinely fresh data to disk (see todo.md's "ROOT CAUSED
    # 2026-08-05" entry for the full trace). The sync itself
    # (_sync_post_refresh_tracking_step -> sync_sport_post_refresh_tracking)
    # is already safe to call this way: it only reads whatever odds/props
    # files actually exist on disk (per-league for soccer), wraps its own
    # work in try/except, and reports its own ok/failure back into
    # sport_result below regardless -- there was never a correctness reason
    # to require every OTHER step to have succeeded first, only a
    # historical accident of using the same blanket flag everywhere.
    #
    # any(...) instead: attempt the sync whenever at least one step in this
    # sport's refresh actually ran and succeeded, so a genuinely healthy
    # league's data still reaches odds_history even when a sibling league
    # is broken. A wholesale failure (zero successful steps, or an early
    # return before this point at all -- see _validate_source_root's
    # source_error path above) still correctly skips it, since there is
    # nothing on disk worth syncing in that case.
    sport_had_a_successful_step = any(bool(step.get("ok")) for step in sport_result["refresh_steps"])
    _log_memory("sport_step_post_append_before_post_refresh_check", sport=sport, execution_mode=execution_mode, sport_ok=bool(sport_result.get("ok")), sport_had_a_successful_step=sport_had_a_successful_step)
    post_refresh_gate_entered = execution_mode == "source" and spec.slug in {"mlb", "nba", "wnba", "nhl", "nfl", "ncaab", "wncaab", "ncaaf", "soccer"} and sport_had_a_successful_step
    if post_refresh_gate_entered:
        _log_memory("sport_step_post_append_enter_post_refresh_branch", sport=sport, execution_mode=execution_mode)
        _log_memory("sport_step_post_append_before_post_refresh_root", sport=sport, execution_mode=execution_mode)
        post_refresh_root = _post_refresh_root(spec)
        _log_memory("sport_step_post_append_after_post_refresh_root", sport=sport, execution_mode=execution_mode, source_root=str(post_refresh_root))
        _log_memory("sport_step_post_append_before_tracking_call", sport=sport, execution_mode=execution_mode, source_root=str(post_refresh_root))
        _log_memory(
            "sport_post_refresh_start",
            sport=sport,
            source_root=str(post_refresh_root),
            date=args.date,
            execution_mode=execution_mode,
        )
        tracking_result = _sync_post_refresh_tracking_step(
            sport=spec.slug,
            source_root=post_refresh_root,
            date_str=args.date,
            dry_run=bool(args.dry_run),
        )
        _log_memory("sport_step_post_append_after_tracking_call", sport=sport, execution_mode=execution_mode, source_root=str(post_refresh_root), tracking=_object_summary(tracking_result, name="post_refresh"))
        sport_result["post_refresh"] = tracking_result
        _log_memory("sport_step_post_append_after_post_refresh_set", sport=sport, execution_mode=execution_mode)
        sport_result["generation"]["post_refresh"] = tracking_result
        _log_memory("sport_step_post_append_after_generation_post_refresh_set", sport=sport, execution_mode=execution_mode)
        _log_memory("sport_post_refresh", sport=sport, tracking=_object_summary(tracking_result, name="post_refresh"))
        _log_memory(
            "sport_post_refresh_end",
            sport=sport,
            ok=bool(tracking_result.get("ok")) if isinstance(tracking_result, dict) else None,
            source_root=str(_post_refresh_root(spec)),
            date=args.date,
            execution_mode=execution_mode,
        )
        _log_memory("sport_step_post_append_after_post_refresh_end", sport=sport, execution_mode=execution_mode)
        if not tracking_result["ok"]:
            _log_memory("sport_step_post_append_enter_failed_post_refresh_branch", sport=sport, execution_mode=execution_mode)
            sport_result["ok"] = False
            _log_memory("sport_step_post_append_after_failed_post_refresh_mark", sport=sport, execution_mode=execution_mode, sport_ok=bool(sport_result.get("ok")))
            if not args.continue_on_error:
                _log_memory("sport_step_post_append_before_failed_post_refresh_finalize", sport=sport, execution_mode=execution_mode)
                _log_memory(
                    f"{sport}_refresh",
                    sport=sport,
                    rows_loaded=_sport_rows_loaded(sport_result),
                    refresh_steps=_object_summary(sport_result["refresh_steps"], name="refresh_steps"),
                    generation_steps=_object_summary(sport_result["generation"]["steps"], name="generation_steps"),
                    same_object=bool(sport_result["refresh_steps"] is sport_result["generation"]["steps"]),
                    failed_stage="post_refresh",
                    before=sport_start_memory,
                    after=_phase_memory_snapshot(),
                )
                return _finalize_sport_result(sport_result)
            _log_memory("sport_step_post_append_after_failed_post_refresh_branch", sport=sport, execution_mode=execution_mode)

    if not args.skip_mirror and (execution_mode == "ingest" or sport_result["ok"]):
        if _hosted_source_mode_writes_directly(spec=spec, execution_mode=execution_mode, mirror_only=execution_mode == "ingest"):
            timestamp = _utc_now()
            mirror_result = {
                "name": spec.mirror_script_name.replace(".ps1", ""),
                "description": "Skipped mirror script because source mode already writes directly into SYNDICATE_DATA_ROOT.",
                "cwd": str(REPO_ROOT),
                "command": [],
                "return_code": 0,
                "started_at": timestamp,
                "finished_at": timestamp,
                "stdout": "",
                "stderr": "",
                "ok": True,
                "dry_run": bool(args.dry_run),
                "skipped": True,
            }
        else:
            mirror_result = _run_command(
                _mirror_command(
                    spec.mirror_script_name,
                    date=args.date,
                    sport=spec.slug,
                    mirror_only=execution_mode == "ingest",
                ),
                dry_run=bool(args.dry_run),
            )
        sport_result["mirror"] = mirror_result
        if isinstance(sport_result.get("ingestion"), dict):
            sport_result["ingestion"]["step"] = mirror_result
        _log_memory("sport_mirror", sport=sport, mirror=_object_summary(mirror_result, name="mirror"))
        _compact_step_result(mirror_result)
        if not mirror_result["ok"]:
            sport_result["ok"] = False
            if not args.continue_on_error:
                _log_memory(
                    f"{sport}_refresh",
                    sport=sport,
                    rows_loaded=_sport_rows_loaded(sport_result),
                    refresh_steps=_object_summary(sport_result["refresh_steps"], name="refresh_steps"),
                    generation_steps=_object_summary(sport_result["generation"]["steps"], name="generation_steps"),
                    same_object=bool(sport_result["refresh_steps"] is sport_result["generation"]["steps"]),
                    failed_stage="mirror",
                    before=sport_start_memory,
                    after=_phase_memory_snapshot(),
                )
                return _finalize_sport_result(sport_result)

    published_manifest = _publish_sport_manifest_threadsafe(
        sport=spec.slug,
        artifact_paths=_sport_artifact_paths(sport_result),
        metadata=_sport_control_plane_metadata(
            sport_result,
            date=args.date,
            phase=args.phase,
            execution_mode=execution_mode,
            refresh_mode=refresh_mode,
        ),
    )
    sport_result["sport_manifest"] = published_manifest
    _log_memory("sport_end", sport=sport, result=_object_summary(sport_result, name="sport_result"))
    _log_memory(
        f"{sport}_refresh",
        sport=sport,
        rows_loaded=_sport_rows_loaded(sport_result),
        refresh_steps=_object_summary(sport_result["refresh_steps"], name="refresh_steps"),
        generation_steps=_object_summary(sport_result["generation"]["steps"], name="generation_steps"),
        same_object=bool(sport_result["refresh_steps"] is sport_result["generation"]["steps"]),
        artifact_paths_len=len(_sport_artifact_paths(sport_result)),
        before=sport_start_memory,
        after=_phase_memory_snapshot(),
    )
    _finalize_sport_result(sport_result)
    del published_manifest
    return sport_result


def _build_summary(args: argparse.Namespace) -> dict[str, Any]:
    selected = _parse_sports(args.sports)
    execution_mode = _resolve_execution_mode(getattr(args, "execution_mode", None), mirror_only=bool(args.mirror_only))
    summary_start_memory = _phase_memory_snapshot()
    summary: dict[str, Any] = {
        "date": args.date,
        "phase": args.phase,
        "sports": selected,
        "skip_mirror": bool(args.skip_mirror),
        "mirror_only": execution_mode == "ingest",
        "execution_mode": execution_mode,
        "dry_run": bool(args.dry_run),
        "results": [],
        "started_at": _utc_now(),
    }
    _log_memory(
        "summary_start",
        sports=selected,
        execution_mode=execution_mode,
        summary=_object_summary(summary, name="summary"),
        results=_object_summary(summary["results"], name="results"),
        rows_loaded=0,
        before=summary_start_memory,
        after=summary_start_memory,
    )

    any_failure = False
    # `odds-lane-sport-deadline`: steps a sport defers (NHL's live generation) run after
    # every sport's own turn. None = switch off: every step runs inline, as before.
    deferred: list[tuple[str, RefreshStep]] | None = [] if _odds_lane_step_deadline_enabled() else None
    serial_sport_refresh_raw = os.environ.get("SYNDICATE_SERIAL_SPORT_REFRESH")
    serial_sport_refresh_enabled = _serial_sport_refresh_enabled()
    max_workers = 1 if serial_sport_refresh_enabled else min(len(selected), 4)
    print(
        "[refresh_odds_sources] serial_gate "
        f"raw={serial_sport_refresh_raw!r} "
        f"enabled={serial_sport_refresh_enabled} "
        f"selected={selected} "
        f"max_workers={max_workers}",
        flush=True,
    )
    if max_workers <= 1:
        for sport in selected:
            log_all_process_memory("before_sport_launch", sport=sport, execution_mode=execution_mode, concurrency="sequential")
            log_runtime_memory("before_sport_launch", sport=sport, execution_mode=execution_mode, concurrency="sequential")
            sport_result = _run_sport_refresh(args, sport, execution_mode, deferred)
            log_all_process_memory(
                "after_sport_launch",
                sport=sport,
                execution_mode=execution_mode,
                concurrency="sequential",
                ok=bool(sport_result.get("ok")) if isinstance(sport_result, dict) else None,
            )
            log_runtime_memory(
                "after_sport_launch",
                sport=sport,
                execution_mode=execution_mode,
                concurrency="sequential",
                ok=bool(sport_result.get("ok")) if isinstance(sport_result, dict) else None,
            )
            if not sport_result.get("ok"):
                any_failure = True
            summary["results"].append(sport_result)
            _log_memory("summary_append_sequential", sport=sport, results_len=len(summary["results"]), result=_object_summary(sport_result, name="sport_result"))
            sport_ok = bool(sport_result.get("ok"))
            del sport_result
            gc.collect()
            if not args.continue_on_error and not sport_ok:
                summary["finished_at"] = _utc_now()
                summary["ok"] = False
                return summary
        if deferred:
            by_sport = {str(item.get("sport")): item for item in summary["results"] if isinstance(item, dict)}
            if _run_deferred_steps(args, deferred, by_sport, execution_mode):
                any_failure = True
    else:
        results_by_sport: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {}
            for sport in selected:
                log_all_process_memory("before_sport_launch", sport=sport, execution_mode=execution_mode, concurrency="parallel")
                log_runtime_memory("before_sport_launch", sport=sport, execution_mode=execution_mode, concurrency="parallel")
                futures[executor.submit(_run_sport_refresh, args, sport, execution_mode, deferred)] = sport
            for future in as_completed(futures):
                sport = futures[future]
                try:
                    sport_result = future.result()
                except Exception as exc:
                    sport_result = {
                        "sport": sport,
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                results_by_sport[sport] = sport_result
                log_all_process_memory(
                    "after_sport_launch",
                    sport=sport,
                    execution_mode=execution_mode,
                    concurrency="parallel",
                    ok=bool(sport_result.get("ok")) if isinstance(sport_result, dict) else None,
                )
                log_runtime_memory(
                    "after_sport_launch",
                    sport=sport,
                    execution_mode=execution_mode,
                    concurrency="parallel",
                    ok=bool(sport_result.get("ok")) if isinstance(sport_result, dict) else None,
                )
                if not sport_result.get("ok"):
                    any_failure = True
                _log_memory(
                    "summary_future_complete",
                    sport=sport,
                    results_by_sport_len=len(results_by_sport),
                    result=_object_summary(sport_result, name="sport_result"),
                    rows_loaded=_sport_rows_loaded(sport_result) if isinstance(sport_result, dict) else None,
                )
                sport_ok = bool(sport_result.get("ok"))
                del sport_result
                gc.collect()
                if not args.continue_on_error and not sport_ok:
                    break

        if deferred and (args.continue_on_error or not any_failure):
            if _run_deferred_steps(args, deferred, results_by_sport, execution_mode):
                any_failure = True

        for sport in selected:
            sport_result = results_by_sport.get(sport)
            if sport_result is None:
                sport_result = {"sport": sport, "ok": False, "error": "Refresh did not complete."}
                any_failure = True
            summary["results"].append(sport_result)
            _log_memory(
                "summary_append_parallel",
                sport=sport,
                results_len=len(summary["results"]),
                result=_object_summary(sport_result, name="sport_result"),
                rows_loaded=_sport_rows_loaded(sport_result) if isinstance(sport_result, dict) else None,
            )
            sport_ok = bool(sport_result.get("ok"))
            del sport_result
            gc.collect()
            if not args.continue_on_error and not sport_ok:
                summary["finished_at"] = _utc_now()
                summary["ok"] = False
                _log_memory(
                    "summary_end",
                    summary=_object_summary(summary, name="summary"),
                    results=_object_summary(summary["results"], name="results"),
                    results_by_sport=_object_summary(results_by_sport, name="results_by_sport"),
                    rows_loaded=sum((_sport_rows_loaded(item) or 0) for item in summary["results"] if isinstance(item, dict)),
                    before=summary_start_memory,
                    after=_phase_memory_snapshot(),
                )
                return summary

        results_by_sport.clear()
        del results_by_sport
        gc.collect()

    summary["finished_at"] = _utc_now()
    summary["ok"] = not any_failure
    summary_rows_loaded = sum((_sport_rows_loaded(item) or 0) for item in summary.get("results", []) if isinstance(item, dict))
    _log_memory(
        "summary_before_parity",
        summary=_object_summary(summary, name="summary"),
        results=_object_summary(summary.get("results", []), name="results"),
        rows_loaded=summary_rows_loaded,
        before=summary_start_memory,
        after=_phase_memory_snapshot(),
    )
    publish_parity_paths: list[str] = []
    for sport_result in summary.get("results", []) if isinstance(summary.get("results"), list) else []:
        if not isinstance(sport_result, dict):
            continue
        publish_parity_paths.extend(_sport_artifact_paths(sport_result))
    summary["publish_parity"] = build_publish_parity_summary(
        date=summary.get("date"),
        forced_paths=publish_parity_paths,
        intelligence_paths=[],
    )
    summary["coverage_audit"] = _build_odds_coverage_audit(requested_date=str(summary.get("date") or "").strip())
    _log_memory(
        "summary_end",
        summary=_object_summary(summary, name="summary"),
        results=_object_summary(summary.get("results", []), name="results"),
        publish_parity_paths_count=len(publish_parity_paths),
        rows_loaded=summary_rows_loaded,
        before=summary_start_memory,
        after=_phase_memory_snapshot(),
    )
    return summary


def main() -> int:
    child_pid = os.getpid()
    startup_memory = _phase_memory_snapshot()

    def _emit_child_exit() -> None:
        _stop_all_process_memory_heartbeat()
        print(f"CHILD_PROCESS_EXIT ts={_utc_now()} pid={child_pid} ppid={os.getppid()}", file=sys.stderr, flush=True)
        _dump_main_thread_stack(label="child_exit")
        _dump_child_runtime_state(label="atexit")

    def _emit_exit_memory() -> None:
        _stop_all_process_memory_heartbeat()
        log_all_process_memory("before_exit", script="refresh_odds_sources", pid=child_pid)
        log_runtime_memory("before_exit", script="refresh_odds_sources", pid=child_pid)

    atexit.register(_emit_child_exit)
    atexit.register(_emit_exit_memory)

    parser = argparse.ArgumentParser(
        description="Refresh pregame/live odds in the source sport repos, then optionally mirror the refreshed artifacts into Syndicate.",
    )
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"), help="Target date (YYYY-MM-DD) for date-based sports.")
    parser.add_argument("--sports", default="all", help="Comma-separated sport slugs or 'all'.")
    parser.add_argument("--phase", choices=("pregame", "live", "all"), default="all")
    parser.add_argument("--mode", choices=("fast", "full"), default="full", help="Fast mode skips expensive rebuild steps; full preserves existing behavior.")
    parser.add_argument("--regions", default="us", help="Odds regions forwarded to source refresh commands where supported.")
    parser.add_argument("--bookmakers", default="", help="Optional bookmaker filter forwarded to source refresh commands where supported.")
    parser.add_argument("--markets", default="", help="Optional market filter forwarded to source refresh commands where supported.")
    parser.add_argument("--season", type=int, default=None, help="Optional season override for weekly sports like NFL.")
    parser.add_argument("--week", type=int, default=None, help="Optional week override for weekly sports like NFL/NCAAF.")
    parser.add_argument("--skip-mirror", action="store_true", help="Refresh source repos only; do not run the Syndicate mirror scripts.")
    parser.add_argument("--execution-mode", choices=("source", "ingest"), default="source", help="Choose whether to run source-owned refresh generation or ingest-only mirror/import steps.")
    parser.add_argument("--mirror-only", action="store_true", help="Skip source refresh and only run the Syndicate mirror scripts.")
    parser.add_argument("--force-refresh", action="store_true", help="Bypass cached-output reuse for sports that support it (WNBA/NBA) and force a fresh regenerate.")
    parser.add_argument(
        "--force-refresh-sports",
        default="",
        help="Comma-separated sport slugs to scope --force-refresh to (e.g. an NBA-only injury change). "
        "Omit to force-refresh every force-refresh-capable sport in --sports, matching prior behavior.",
    )
    parser.add_argument(
        "--wnba-only-matchups",
        default="",
        help="Comma-separated HOME-AWAY tricode pairs (e.g. LVA-NYL,SEA-CHI) forwarded to "
        "refresh_wnba_oddsapi_props.py's --only-matchups when --force-refresh applies to wnba. "
        "Omit to resimulate WNBA's whole slate as today.",
    )
    parser.add_argument(
        "--soccer-leagues",
        default="",
        help=(
            "Comma-separated soccer league slugs to build steps for (default: every league in season "
            "for --date). Lets a caller run one league per job instead of all ten -- see #282."
        ),
    )
    parser.add_argument(
        "--soccer-date",
        default="",
        help=(
            "Pin soccer's simulation/picks scope to exactly this date instead of resolving the "
            "horizon-bounded matchweek. Pairs with --soccer-leagues to make one job == one league-date."
        ),
    )
    parser.add_argument("--continue-on-error", action="store_true", default=True, help="Continue across sports even when one refresh fails.")
    parser.add_argument("--no-continue-on-error", action="store_false", dest="continue_on_error")
    parser.add_argument("--dry-run", action="store_true", help="Resolve commands and source roots without executing refresh or mirror steps.")
    parser.add_argument("--audit-coverage", action="store_true", help="Print a cross-sport odds coverage audit without running refresh commands.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON output.")
    parser.add_argument("--list", action="store_true", help="List supported sports and exit.")
    args = parser.parse_args()
    global _LEDGER_DATE
    _LEDGER_DATE = str(getattr(args, 'date', '') or '')

    if args.list:
        payload = {
            "sports": [
                {
                    "sport": spec.slug,
                    "source_repo": spec.source_repo_name,
                    "source_root_env_var": _source_root_env_var(spec.slug),
                    "mirror_script": spec.mirror_script_name,
                    "notes": spec.notes,
                }
                for spec in REGISTRY.values()
            ]
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.audit_coverage:
        payload = {
            "ok": True,
            "date": args.date,
            "coverage_audit": _build_odds_coverage_audit(requested_date=args.date),
        }
        print(json.dumps(payload, indent=2))
        return 0

    try:
        _log_memory("startup", child_pid=child_pid, argv=list(sys.argv), before=startup_memory, after=_phase_memory_snapshot())
        log_all_process_memory("startup", script="refresh_odds_sources", pid=child_pid, argv=list(sys.argv))
        log_runtime_memory("startup", script="refresh_odds_sources", pid=child_pid, argv=list(sys.argv))
        _start_all_process_memory_heartbeat(label="refresh_odds_sources")
        summary = _build_summary(args)
    except Exception as exc:
        payload = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        print(f"CHILD_PROCESS_STARTED argv={json.dumps(sys.argv)} cwd={os.getcwd()} pid={os.getpid()}", file=sys.stderr, flush=True)
        _dump_child_runtime_state(label="json_exception_before_write")
        _dump_main_thread_stack(label="json_exception_before_write")
        print("CHILD_JSON_WRITE_BEGIN", file=sys.stderr, flush=True)
        print(json.dumps(payload, indent=2))
        print(f"CHILD_JSON_WRITE_END ts={_utc_now()} pid={os.getpid()} ppid={os.getppid()}", file=sys.stderr, flush=True)
        _dump_child_runtime_state(label="json_exception_after_write")
        _dump_main_thread_stack(label="json_exception_after_write")
        _start_json_watchdog(label="json_exception_after_write")
        return 1

    summary["odds_control_plane"] = write_odds_control_plane_snapshot(summary)
    _log_memory(
        "artifact_write",
        summary=_object_summary(summary, name="summary"),
        rows_loaded=sum((_sport_rows_loaded(item) or 0) for item in summary.get("results", []) if isinstance(item, dict)),
        before=_phase_memory_snapshot(),
        after=_phase_memory_snapshot(),
    )

    print(f"CHILD_PROCESS_STARTED argv={json.dumps(sys.argv)} cwd={os.getcwd()} pid={os.getpid()}", file=sys.stderr, flush=True)
    if args.json:
        _dump_child_runtime_state(label="json_before_write")
        _dump_main_thread_stack(label="json_before_write")
        print("CHILD_JSON_WRITE_BEGIN", file=sys.stderr, flush=True)
        print(json.dumps(summary, indent=2))
        print(f"CHILD_JSON_WRITE_END ts={_utc_now()} pid={os.getpid()} ppid={os.getppid()}", file=sys.stderr, flush=True)
        print(f"CHILD_JSON_RETURN ts={_utc_now()} pid={os.getpid()} ppid={os.getppid()}", file=sys.stderr, flush=True)
        _dump_child_runtime_state(label="json_after_write")
        _dump_main_thread_stack(label="json_after_write")
        _start_json_watchdog(label="json_after_write")
    else:
        _dump_child_runtime_state(label="non_json_before_write")
        _dump_main_thread_stack(label="non_json_before_write")
        for sport_result in summary.get("results", []):
            sport = sport_result["sport"]
            status = "ok" if sport_result.get("ok") else "failed"
            print(f"[{sport}] {status}")
            if sport_result.get("error"):
                print(f"  - error: {sport_result['error']}")
            for step_result in sport_result.get("refresh_steps", []):
                marker = "dry-run" if step_result.get("dry_run") else ("ok" if step_result.get("ok") else "failed")
                print(f"  - refresh {step_result['name']}: {marker}")
            post_refresh = sport_result.get("post_refresh")
            if isinstance(post_refresh, dict):
                marker = "dry-run" if post_refresh.get("dry_run") else ("ok" if post_refresh.get("ok") else "failed")
                print(f"  - post-refresh {post_refresh['name']}: {marker}")
            mirror = sport_result.get("mirror")
            if isinstance(mirror, dict):
                marker = "dry-run" if mirror.get("dry_run") else ("ok" if mirror.get("ok") else "failed")
                print(f"  - mirror: {marker}")

        _dump_child_runtime_state(label="non_json_after_write")
        _dump_main_thread_stack(label="non_json_after_write")

    _log_memory("finalization", child_pid=child_pid, before=_phase_memory_snapshot(), after=_phase_memory_snapshot())
    print(f"MAIN_RETURN ts={_utc_now()} pid={os.getpid()} ppid={os.getppid()}", file=sys.stderr, flush=True)
    _dump_main_thread_stack(label="main_return")
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())