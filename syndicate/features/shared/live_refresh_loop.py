from __future__ import annotations

import atexit
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from syndicate.features.shared.artifact_publisher import sweep_changed_hot_artifacts
from syndicate.features.shared.ops_refresh import _active_sports_for_date
from syndicate.features.shared.ops_refresh import is_refresh_run_active
from syndicate.features.shared.ops_refresh import RefreshRunRefused
from syndicate.features.shared.ops_refresh import launch_refresh_run
from syndicate.features.shared.schedule_adapter import events_starting_within
from syndicate.features.shared.schedule_adapter import fetch_schedule_for_date
from syndicate.features.shared.schedule_adapter import ScheduleEvent
from syndicate.features.shared.refresh_state_store import data_root
from syndicate.features.shared.refresh_state_store import read_json_file
from syndicate.features.shared.refresh_state_store import read_json_file_result
from syndicate.features.shared.refresh_state_store import reports_root
from syndicate.features.shared.refresh_state_store import write_json_file
from syndicate.features.shared.refresh_state_store import write_text_file
from syndicate.features.shared.source_roots import repo_root_from
from syndicate.features.shared.timezone import central_datetime_from_epoch
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.shared import slate_phase as _slate_phase
from syndicate.features.shared.process_liveness import pid_is_alive
from syndicate.features.shared.process_liveness import process_cmdline
from syndicate.features.shared.service_identity import service_marker

try:
	import fcntl  # type: ignore
except Exception:
	fcntl = None

try:
	import msvcrt  # type: ignore
except Exception:
	msvcrt = None


REPO_ROOT = repo_root_from(__file__)
_LIVE_REFRESH_LOOP_THREAD: threading.Thread | None = None
_LIVE_REFRESH_LOOP_LOCK = threading.Lock()
_LIVE_REFRESH_LOOP_STOP = threading.Event()
_LIVE_REFRESH_PROCESS_LOCK_HANDLE: Any | None = None
# Captured once at import time -- i.e. "when this container/process started."
# refresh-worker runs as a single instance (no horizontal scaling in
# render.yaml), so a shared active-run pointer whose started_at predates this
# process's own start can only have been written by a previous, now-dead
# container. That's a strictly more certain signal than PID+cmdline
# comparison for the cross-container-restart case specifically -- confirmed
# in production 2026-07-21: a container only 14 seconds past its own deploy
# already reported "previous_run_still_active" from a pointer that had to
# predate it, suggesting the PID/cmdline check alone wasn't reliably
# detecting staleness across a full container restart.
_PROCESS_STARTED_AT = datetime.now(timezone.utc)


def _utc_now() -> str:
	return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _env_bool(name: str, *, default: bool = False) -> bool:
	raw = str(os.environ.get(name) or "").strip().lower()
	if not raw:
		return bool(default)
	return raw in {"1", "true", "yes", "on"}


def _reports_root() -> Path:
	return reports_root()


def _meta_dir() -> Path:
	path = _reports_root() / "live_refresh_loop"
	path.mkdir(parents=True, exist_ok=True)
	return path


# A tick's `result` is the LAUNCH-TIME snapshot of the odds run it started
# (`launch_refresh_run` returns state="running" + pid) and the tick file is
# written once, at tick end. Nothing rewrites it when the run exits, so between
# ticks it reads "running" for a process that is gone. MEASURED 2026-10-02 on
# the local fleet (lane `live-odds-latest-tick-stale`): tick 13:54:57-13:55:35Z
# launched run 20261002_135535, which ended `failed exitCode=1` at 13:55:48Z
# per its own `refresh_job_status.json` -- while the served tick said
# `running` for the next 11+ minutes (pregame ticks were that far apart). That
# stale "running" blocked a careful fleet restart for its whole 10-minute wait.
#
# The run already records its outcome in the SHARED store the web reads, so the
# fix is a read: overlay the run's terminal state onto the served snapshot. The
# launch value is kept as `launchState`; nothing the tick launches changes.
# Same terminal set as `ops_refresh._TERMINAL_REFRESH_STATES`.
_TICK_RESULT_TERMINAL_STATES = frozenset({"finished", "failed", "canceled"})


def reconcile_tick_result(tick: Any, read_json: Any) -> Any:
	"""`tick` with a launch-time `result.state == "running"` replaced by the run's
	TERMINAL state from `<artifacts_dir>/refresh_job_status.json`, when it has one.

	Returns `tick` unchanged when there is nothing to reconcile, the status is
	unreadable, or the run is still non-terminal -- an unknown never becomes
	"finished". Never mutates its input.
	"""
	if not isinstance(tick, dict):
		return tick
	result = tick.get("result")
	if not isinstance(result, dict) or str(result.get("state") or "").strip().lower() != "running":
		return tick
	artifacts_dir = str(result.get("artifacts_dir") or "").strip()
	if not artifacts_dir:
		return tick
	try:
		status = read_json(Path(artifacts_dir) / "refresh_job_status.json")
	except Exception:
		return tick
	if not isinstance(status, dict):
		return tick
	run_state = str(status.get("state") or "").strip().lower()
	if run_state not in _TICK_RESULT_TERMINAL_STATES:
		return tick
	reconciled = dict(result)
	reconciled["launchState"] = result.get("state")
	reconciled["state"] = run_state
	for key in ("exitCode", "finishedAt"):
		if status.get(key) is not None:
			reconciled[key] = status[key]
	reconciled["stateSource"] = "refresh_job_status"
	out = dict(tick)
	out["result"] = reconciled
	return out


def _process_lock_path() -> Path:
	return _meta_dir() / "live_refresh_background_loop.lock"


def _release_process_lock() -> None:
	global _LIVE_REFRESH_PROCESS_LOCK_HANDLE
	handle = _LIVE_REFRESH_PROCESS_LOCK_HANDLE
	if handle is None:
		return
	_LIVE_REFRESH_PROCESS_LOCK_HANDLE = None
	try:
		if fcntl is not None:
			fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
		elif msvcrt is not None:
			handle.seek(0)
			try:
				msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
			except Exception:
				pass
	except Exception:
		pass
	try:
		handle.close()
	except Exception:
		pass


def _acquire_process_lock() -> bool:
	global _LIVE_REFRESH_PROCESS_LOCK_HANDLE
	if _LIVE_REFRESH_PROCESS_LOCK_HANDLE is not None:
		return True
	lock_path = _process_lock_path()
	try:
		handle = open(lock_path, "a+", encoding="utf-8")
	except Exception:
		return False
	try:
		handle.seek(0)
		handle.write(f"pid={os.getpid()}\n")
		handle.truncate()
		handle.flush()
	except Exception:
		pass
	try:
		if fcntl is not None:
			fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
		elif msvcrt is not None:
			handle.seek(0)
			msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
		_LIVE_REFRESH_PROCESS_LOCK_HANDLE = handle
		return True
	except Exception:
		try:
			handle.close()
		except Exception:
			pass
		return False


def _is_live_refresh_loop_enabled() -> bool:
	return _env_bool("SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP", default=False)


def _live_refresh_loop_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 60)
	except Exception:
		value = 60
	return max(5, int(value))


def _live_refresh_loop_idle_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_IDLE_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 900)
	except Exception:
		value = 900
	return max(60, int(value))


def _live_refresh_loop_adaptive_enabled() -> bool:
	return _env_bool("SYNDICATE_LIVE_ODDS_REFRESH_ADAPTIVE", default=True)


def _mlb_live_game_via_report_probe(date_str: str) -> tuple[bool, str]:
	"""(is_live, reason). The reason is the whole point -- see `_mlb_has_live_game`.

	Every branch that returns False names itself. `no_payload` in particular is
	NOT the same fact as `live=0`: the first means this service could not read
	the report at all (absent on its own disk, or a keyvalue-backed
	`read_json_file` that never sees a disk-only artifact), the second means it
	read it and there are genuinely no live games. They have opposite fixes and
	were previously indistinguishable.
	"""
	path = data_root() / "mlb_source" / "source_artifacts" / "data" / "live_lens" / f"live_lens_report_{date_str.replace('-', '_')}.json"
	payload = read_json_file(path)
	if payload is None:
		return False, "no_payload"
	if not isinstance(payload, dict):
		return False, f"payload_type:{type(payload).__name__}"
	counts = payload.get("counts")
	if not isinstance(counts, dict):
		return False, "no_counts"
	raw = counts.get("live")
	try:
		live = int(raw or 0)
	except (TypeError, ValueError):
		return False, f"live_unparsable:{raw!r}"
	return live > 0, f"live={live}"


def _mlb_has_live_game_via_report(date_str: str) -> bool:
	return _mlb_live_game_via_report_probe(date_str)[0]


def _mlb_live_game_via_schedule_probe(date_str: str, *, timeout_s: float = 15.0) -> tuple[bool, str]:
	"""(is_live, reason). Authoritative source, and it had SIX silent failures.

	A bare `except Exception` previously collapsed a subprocess TIMEOUT, a
	missing interpreter and a crashed helper into the same `False` that a
	genuinely empty slate produces. A timeout is the one that matters most here:
	this shells out to a network call on a 15s budget, so a slow StatsAPI reads
	as "no games are live" and silently drops the loop to the 2-hour pregame
	cadence mid-slate.
	"""
	helper = REPO_ROOT / "scripts" / "fetch_mlb_live_game_pks_for_date.py"
	if not helper.exists():
		return False, "helper_missing"
	python_exe = sys.executable if (sys.executable and Path(sys.executable).exists()) else "python"
	try:
		result = subprocess.run(
			[python_exe, str(helper), "--date", date_str],
			cwd=str(REPO_ROOT),
			capture_output=True,
			text=True,
			timeout=timeout_s,
		)
	except subprocess.TimeoutExpired:
		# Called out separately because it is the failure that looks most like
		# a healthy negative and is the likeliest on a live slate.
		return False, f"timeout:{timeout_s}s"
	except Exception as exc:
		return False, f"launch_failed:{type(exc).__name__}"
	if result.returncode != 0:
		detail = (result.stderr or "").strip().replace("\n", " ")[:80]
		return False, f"exit={result.returncode}:{detail}"
	try:
		payload = json.loads(result.stdout or "{}")
	except Exception:
		return False, f"bad_json:{(result.stdout or '').strip()[:60]!r}"
	if not isinstance(payload, dict):
		return False, f"payload_type:{type(payload).__name__}"
	live_game_pks = payload.get("live_game_pks")
	if not isinstance(live_game_pks, list):
		return False, "no_live_game_pks_key"
	return len(live_game_pks) > 0, f"pks={len(live_game_pks)}"


def _mlb_has_live_game_via_schedule(date_str: str, *, timeout_s: float = 15.0) -> bool:
	return _mlb_live_game_via_schedule_probe(date_str, timeout_s=timeout_s)[0]


# Log state for the probe below. Transitions ALWAYS log; a steady state logs at
# most once per interval, so the line is useful during an incident without
# adding a per-tick line to a channel that already carries ~125/minute.
_MLB_LIVE_PROBE_LOG: dict[str, Any] = {"decision": None, "at": 0.0}
_MLB_LIVE_PROBE_LOG_MIN_INTERVAL_S = 300.0

# Last time either leg positively said "a game is live". Used only to ride out a
# leg that could not answer -- never to override one that answered "no".
_MLB_LIVE_LAST_TRUE: dict[str, float] = {"at": 0.0}
_MLB_LIVE_HYSTERESIS_SECONDS = 600.0

# A probe reason is DEFINITIVE when the source answered the question. `live=0`
# and `pks=0` mean "I looked, nothing is live" -- a slate genuinely ending, which
# must take effect immediately. Everything else (`timeout:`, `exit=`,
# `no_payload`, `bad_json:`, `helper_missing`, `launch_failed:`) means the
# source could not answer, which is not evidence that nothing is live.
_DEFINITIVE_PROBE_PREFIXES = ("live=", "pks=")


def _probe_reason_is_indeterminate(reason: str) -> bool:
    return not str(reason or "").startswith(_DEFINITIVE_PROBE_PREFIXES)


def _log_mlb_live_probe(decision: bool, report_reason: str, schedule_reason: str) -> None:
	now = time.time()
	changed = _MLB_LIVE_PROBE_LOG.get("decision") != decision
	if not changed and (now - float(_MLB_LIVE_PROBE_LOG.get("at") or 0.0)) < _MLB_LIVE_PROBE_LOG_MIN_INTERVAL_S:
		return
	_MLB_LIVE_PROBE_LOG["decision"] = decision
	_MLB_LIVE_PROBE_LOG["at"] = now
	print(
		f"[live_refresh_loop] MLB_LIVE_PROBE live={decision} "
		f"report={report_reason} schedule={schedule_reason}"
		f"{' CHANGED' if changed else ''}",
		flush=True,
	)


def _mlb_has_live_game(date_str: str) -> bool:
	# live_lens_report_<date>.json's own generation cadence/timing can lag
	# actual game state (its rebuild is a separate step from this adaptive
	# phase check), which left the odds-refresh loop stuck reporting
	# anyLive=false -- and therefore never switching to live-phase odds
	# refresh -- through an entire live game on 2026-07-17 despite the report
	# itself showing counts.live>0 moments earlier. The schedule-status check
	# is authoritative and decoupled from that report's own timing, so either
	# source saying "live" is enough.
	#
	# RECURRED 2026-08-10, and the reason it took 90 minutes to diagnose is that
	# BOTH sources returned a bare False. MLB sat on the 2-hour pregame sweep
	# interval from first pitch (BOS @ TOR live at 22:5xZ) until ~23:01Z, so the
	# shard took no writes for 91 minutes and F1/F3/F5 plus every `*_alt` market
	# were absent from the board -- those are fetched only on the per-event path
	# this gate skips.
	#
	# Both inputs were CORRECT when checked by hand at the time: the report read
	# `counts.live=2` and the helper returned two live game pks. So the failure
	# was in this evaluation, not in the data, and nothing recorded which of the
	# eight paths to False was taken. That is what the probes now emit.
	report_live, report_reason = _mlb_live_game_via_report_probe(date_str)
	if report_live:
		_MLB_LIVE_LAST_TRUE["at"] = time.time()
		_log_mlb_live_probe(True, report_reason, "not_consulted")
		return True
	schedule_live, schedule_reason = _mlb_live_game_via_schedule_probe(date_str)
	if schedule_live:
		_MLB_LIVE_LAST_TRUE["at"] = time.time()
		_log_mlb_live_probe(True, report_reason, schedule_reason)
		return True

	# HYSTERESIS, and it is the fix rather than the diagnostic (`#339`).
	#
	# Measured 2026-08-11: `report=no_payload` on EVERY evaluation on
	# live-odds-worker, because that path is keyvalue-backed while the report is
	# written to disk (`project_keyvalue_artifact_split_blinds_guards`). So the
	# "either source is enough" redundancy added on 2026-07-17 has been running
	# on ONE leg, and a single 15s subprocess timeout flips a live slate to the
	# 2-hour pregame interval. That is a sufficient mechanism for the 91-minute
	# capture stall the same evening.
	#
	# The distinction that makes this safe is the one the probes now emit: a leg
	# that ANSWERED "nothing is live" (`pks=0`, `live=0`) is a definitive
	# negative and must be honoured immediately -- a slate really does end. A leg
	# that could not answer (`timeout`, `exit=`, `no_payload`, `bad_json`) is not
	# evidence of anything, and treating it as "not live" is the bug.
	#
	# So: only when NO leg gave a definitive negative do we hold the last known
	# TRUE, and only briefly. Bounded at 10 minutes because the cost of holding
	# too long is sweeping a finished slate at live cadence for a few extra
	# ticks, while the cost of releasing too early is what happened tonight.
	definitive_negative = not _probe_reason_is_indeterminate(report_reason) or not _probe_reason_is_indeterminate(schedule_reason)
	if not definitive_negative:
		since = time.time() - float(_MLB_LIVE_LAST_TRUE.get("at") or 0.0)
		if 0 < since < _MLB_LIVE_HYSTERESIS_SECONDS:
			print(
				f"[live_refresh_loop] MLB_LIVE_PROBE_HELD live=True(held) "
				f"report={report_reason} schedule={schedule_reason} "
				f"since_last_true_s={round(since, 1)} bound_s={_MLB_LIVE_HYSTERESIS_SECONDS}",
				flush=True,
			)
			return True

	_log_mlb_live_probe(False, report_reason, schedule_reason)
	return False


def _espn_has_live_game(sport: str, date_str: str, *, timeout_s: float = 12.0) -> bool:
	# Independent, authoritative fallback for the same class of bug fixed for
	# MLB above: each sport's _has_live_game check below trusts a locally
	# written artifact from a decoupled process (its own live-state/odds
	# tick), and if that process's rebuild cadence lags actual game state,
	# the adaptive phase decision silently starves live games of live odds
	# with no error surfaced anywhere. ESPN's public scoreboard API is
	# already used for exactly this purpose elsewhere in this repo (see
	# syndicate/features/wnba/cards.py's _public_scoreboard_live_state_payload).
	helper = REPO_ROOT / "scripts" / "fetch_espn_live_status_for_date.py"
	if not helper.exists():
		return False
	python_exe = sys.executable if (sys.executable and Path(sys.executable).exists()) else "python"
	try:
		result = subprocess.run(
			[python_exe, str(helper), "--sport", sport, "--date", date_str],
			cwd=str(REPO_ROOT),
			capture_output=True,
			text=True,
			timeout=timeout_s,
		)
		if result.returncode != 0:
			return False
		payload = json.loads(result.stdout or "{}")
		live_event_ids = payload.get("live_event_ids") if isinstance(payload, dict) else None
		return isinstance(live_event_ids, list) and len(live_event_ids) > 0
	except Exception:
		return False


def _wnba_has_live_game_via_artifact(date_str: str) -> bool:
	path = data_root() / "wnba_source" / "source_artifacts" / "data" / "processed" / "live_snapshots" / f"live_state_{date_str}.jsonl"
	try:
		if not path.exists():
			return False
		last_line: str | None = None
		with path.open("r", encoding="utf-8") as handle:
			for raw_line in handle:
				stripped = raw_line.strip()
				if stripped:
					last_line = stripped
		if not last_line:
			return False
		record = json.loads(last_line)
	except Exception:
		return False
	payload = record.get("payload") if isinstance(record, dict) else None
	games = payload.get("games") if isinstance(payload, dict) else None
	if not isinstance(games, list):
		return False
	return any(bool(game.get("in_progress")) for game in games if isinstance(game, dict))


def _wnba_has_live_game(date_str: str) -> bool:
	if _wnba_has_live_game_via_artifact(date_str):
		return True
	return _espn_has_live_game("wnba", date_str)


def _nba_has_live_game_via_artifact(date_str: str) -> bool:
	path = data_root() / "nba_source" / "source_artifacts" / "data" / "processed" / "live_snapshots" / f"live_state_{date_str}.jsonl"
	try:
		if not path.exists():
			return False
		last_line: str | None = None
		with path.open("r", encoding="utf-8") as handle:
			for raw_line in handle:
				stripped = raw_line.strip()
				if stripped:
					last_line = stripped
		if not last_line:
			return False
		record = json.loads(last_line)
	except Exception:
		return False
	payload = record.get("payload") if isinstance(record, dict) else None
	games = payload.get("games") if isinstance(payload, dict) else None
	if not isinstance(games, list):
		return False
	return any(bool(game.get("in_progress")) for game in games if isinstance(game, dict))


def _nba_has_live_game(date_str: str) -> bool:
	if _nba_has_live_game_via_artifact(date_str):
		return True
	return _espn_has_live_game("nba", date_str)


def _nhl_has_live_game_via_artifact(date_str: str) -> bool:
	path = data_root() / "nhl_source" / "source_artifacts" / "data" / "odds" / "games" / f"date={date_str}" / "scoreboard.csv"
	if not path.exists():
		return False
	try:
		with path.open("r", encoding="utf-8", newline="") as handle:
			rows = list(csv.DictReader(handle))
	except Exception:
		return False
	return any(str(row.get("gameState") or "").strip().upper() in {"LIVE", "CRIT"} for row in rows)


def _nhl_has_live_game(date_str: str) -> bool:
	if _nhl_has_live_game_via_artifact(date_str):
		return True
	return _espn_has_live_game("nhl", date_str)


def _nfl_has_live_game(date_str: str) -> bool:
	# No local live-state artifact of their own (unlike WNBA/NBA/NHL/soccer
	# above) -- NFL/NCAAF's own refresh steps aren't date-scoped so they've
	# never needed one. ESPN's scoreboard is the only signal, same as it is
	# for every sport above as a fallback.
	return _espn_has_live_game("nfl", date_str)


def _ncaaf_has_live_game(date_str: str) -> bool:
	return _espn_has_live_game("ncaaf", date_str)


def _soccer_has_live_game_via_artifact(league: str, date_str: str) -> bool:
	# poll_soccer_live_state.py writes {"count": len(games), ...} per
	# league/date -- same fast local-artifact-first shape as the WNBA/NBA
	# checks above, before falling back to ESPN's scoreboard.
	path = data_root() / "soccer_source" / league / "api" / "live_state" / f"live_state_{date_str}.json"
	payload = read_json_file(path)
	if not isinstance(payload, dict):
		return False
	try:
		return int(payload.get("count") or 0) > 0
	except (TypeError, ValueError):
		return False


def _soccer_has_live_game(date_str: str) -> bool:
	# Soccer is 10 independently-scheduled leagues, not one competition --
	# only check leagues currently in season (see
	# syndicate/features/soccer/sources.py's active_leagues_for_date), same
	# scoping _build_soccer_steps() in refresh_odds_sources.py already uses.
	try:
		from syndicate.features.soccer.sources import active_leagues_for_date
		leagues = active_leagues_for_date(date_str)
	except Exception:
		leagues = []
	for league in leagues:
		if _soccer_has_live_game_via_artifact(league, date_str):
			return True
		if _espn_has_live_game(league, date_str):
			return True
	return False


_LIVE_STATUS_CHECKERS = {
	"mlb": _mlb_has_live_game,
	"wnba": _wnba_has_live_game,
	"nba": _nba_has_live_game,
	"nhl": _nhl_has_live_game,
	"soccer": _soccer_has_live_game,
	"nfl": _nfl_has_live_game,
	"ncaaf": _ncaaf_has_live_game,
}


def _any_tracked_sport_game_live() -> bool:
	date_str = central_today_iso()
	configured = _live_refresh_loop_sports()
	sports = [item.strip().lower() for item in configured.split(",") if item.strip()] if configured else list(_LIVE_STATUS_CHECKERS.keys())
	for sport in sports:
		checker = _LIVE_STATUS_CHECKERS.get(sport)
		if checker is not None and checker(date_str):
			return True
	return False


def _any_tracked_sport_has_upcoming_game(date_str: str, *, now_epoch: float) -> bool:
	# #15 follow-up (2026-08-04): the off-hours gate below used ONE flat
	# ceiling regardless of whether a tracked sport actually had a game
	# still ahead of us today -- real pregame line movement (steam moves,
	# CLV-relevant drift) happens in exactly that window, and a flat 3600s
	# blackout meant a late-starting slate could see just one or two real
	# captures across its entire pregame period. Reuses fetch_schedule_for_date
	# (already TTL-cached, already covers all 7 tracked sports, already used
	# for the same "is a kickoff coming up" question by
	# _any_gated_sport_event_within_force_window above) rather than adding a
	# second per-sport artifact reader alongside _LIVE_STATUS_CHECKERS'.
	configured = _live_refresh_loop_sports()
	sports = [item.strip().lower() for item in configured.split(",") if item.strip()] if configured else list(_LIVE_STATUS_CHECKERS.keys())
	for sport in sports:
		try:
			events = fetch_schedule_for_date(sport, date_str)
		except Exception:
			continue
		for event in events:
			# Defensive, not just tidy: fetch_schedule_for_date's real
			# contract is list[ScheduleEvent], but this must never be the
			# reason a tick blows up if a caller's test double or a future
			# refactor hands back something else shaped.
			get_start_epoch = getattr(event, "start_time_epoch", None)
			if not callable(get_start_epoch):
				continue
			try:
				start_epoch = get_start_epoch()
			except Exception:
				continue
			if start_epoch is not None and start_epoch > now_epoch:
				return True
	return False


def _lineup_check_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_LINEUP_CHECK_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 1800)
	except Exception:
		value = 1800
	return max(300, int(value))


def _last_lineup_check_path() -> Path:
	return _meta_dir() / "last_lineup_check.json"


def _read_last_lineup_check() -> dict[str, Any]:
	payload = read_json_file(_last_lineup_check_path())
	return payload if isinstance(payload, dict) else {}


def _record_lineup_check(epoch: float, date_str: str, fingerprints: dict[str, str | None]) -> None:
	write_json_file(
		_last_lineup_check_path(),
		{"epoch": epoch, "date": date_str, "fingerprints": fingerprints, "recordedAt": _utc_now()},
	)


#: The port writes under this root, as every refresh role sets it. Without it the port would write into its own
#: repo-default data dir inside this checkout, so the fetch does nothing instead.
_LINEUP_INJURY_DATA_ROOT_ENV = {"nba": "NBA_BETTING_DATA_ROOT", "wnba": "WNBA_BETTING_DATA_ROOT"}


def _syndicate_cli_env() -> dict[str, str]:
	env = dict(os.environ)
	existing = str(env.get("PYTHONPATH") or "").strip()
	env["PYTHONPATH"] = str(REPO_ROOT) if not existing else f"{REPO_ROOT}{os.pathsep}{existing}"
	env.setdefault("PYTHONUNBUFFERED", "1")
	return env


def _fetch_injuries(sport: str, date_str: str, *, cli_module: str, timeout_s: float = 90.0) -> bool:
	# Off vendor since 2026-10-14 (lane basketball-lineup-injuries-native, user request): this ran the vendored
	# `<sport>_betting.cli fetch-injuries` from vendor/<sport>_betting_repo with its src on PYTHONPATH. It now runs
	# Syndicate's port (`syndicate.features.<sport>.source_cli.cli`, fetch-injuries parity-proven in the bootstrap
	# parity runs) from this repo, writing through the same <SPORT>_BETTING_DATA_ROOT the vendored CLI inherited.
	if not str(os.environ.get(_LINEUP_INJURY_DATA_ROOT_ENV.get(sport, "")) or "").strip():
		return False
	python_exe = sys.executable if (sys.executable and Path(sys.executable).exists()) else "python"
	try:
		result = subprocess.run(
			[python_exe, "-m", cli_module, "fetch-injuries", "--date", date_str],
			cwd=str(REPO_ROOT),
			env=_syndicate_cli_env(),
			capture_output=True,
			text=True,
			timeout=timeout_s,
		)
		return result.returncode == 0
	except Exception:
		return False


def _hash_file_bytes(path: Path) -> str | None:
	try:
		if not path.exists() or not path.is_file():
			return None
		digest = hashlib.sha256()
		with path.open("rb") as handle:
			for chunk in iter(lambda: handle.read(65536), b""):
				digest.update(chunk)
		return digest.hexdigest()
	except Exception:
		return None


def _basketball_lineup_injury_fingerprint(sport: str, date_str: str) -> str | None:
	# The vendored CLI writes through <sport>_BETTING_DATA_ROOT
	# (= data_root()/<sport>_source/data on Render), while older bootstrap
	# artifacts live under the source_artifacts-nested variant. Hash both so
	# the change-detection actually sees the files fetch-injuries just wrote
	# -- fingerprinting only the source_artifacts path meant a fresh injury
	# report never changed the fingerprint and never forced a resim.
	base = data_root() / f"{sport}_source"
	parts = [
		_hash_file_bytes(base / "data" / "raw" / "injuries.csv"),
		_hash_file_bytes(base / "data" / "processed" / f"league_status_{date_str}.csv"),
		_hash_file_bytes(base / "source_artifacts" / "data" / "raw" / "injuries.csv"),
		_hash_file_bytes(base / "source_artifacts" / "data" / "processed" / f"league_status_{date_str}.csv"),
	]
	if all(part is None for part in parts):
		return None
	return "|".join(part or "" for part in parts)


def _nba_lineup_injury_fingerprint(date_str: str) -> str | None:
	return _basketball_lineup_injury_fingerprint("nba", date_str)


def _wnba_lineup_injury_fingerprint(date_str: str) -> str | None:
	return _basketball_lineup_injury_fingerprint("wnba", date_str)


def _read_csv_rows_lenient(path: Path) -> list[dict[str, str]]:
	try:
		if not path.exists() or not path.is_file():
			return []
		with path.open("r", encoding="utf-8", newline="") as handle:
			return list(csv.DictReader(handle))
	except Exception:
		return []


def _row_team_tricode(row: dict[str, str]) -> str:
	# injuries.csv uses "team" or "team_tri"; league_status_{date}.csv uses
	# "team" (confirmed against the real column names both files' own
	# readers expect -- basketball_props_smart_sim.py's
	# _smart_sim_injuries_excluded_map_for_date_local, lines ~4056/4140/4172).
	# Neither is guaranteed to already be a 3-letter tricode (league_status's
	# reader explicitly normalizes it), so route through the same
	# to_tricode helper the sim engine uses rather than assume the raw value.
	from syndicate.features.shared.basketball_props_smart_sim import _to_tricode_local

	raw = str(row.get("team_tri") or row.get("team") or "").strip()
	if not raw:
		return ""
	return str(_to_tricode_local(raw) or "").strip().upper()


def _wnba_lineup_injury_fingerprint_by_game(date_str: str) -> dict[tuple[str, str], str]:
	# Per-matchup analog of _wnba_lineup_injury_fingerprint above -- that one
	# hashes the WHOLE injuries.csv + league_status_{date}.csv as one
	# sport-wide blob (told you THAT something changed, never WHICH game,
	# same limitation _mlb_sim_input_fingerprint_by_game replaced for MLB).
	# Slices both sources down to one matchup's rows by team tricode --
	# each WNBA team plays at most one game/day, so (home, away) is a
	# sufficient key with zero ScheduleEvent schema changes (unlike MLB,
	# which needed home_team_id/away_team_id added for its numeric-team_id-
	# keyed lineups file).
	try:
		events = fetch_schedule_for_date("wnba", date_str)
	except Exception:
		events = []
	matchups = {
		(str(event.home or "").strip().upper(), str(event.away or "").strip().upper())
		for event in events
		if str(event.home or "").strip() and str(event.away or "").strip()
	}
	if not matchups:
		return {}

	base = data_root() / "wnba_source"
	injuries_rows = _read_csv_rows_lenient(base / "data" / "raw" / "injuries.csv") + _read_csv_rows_lenient(
		base / "source_artifacts" / "data" / "raw" / "injuries.csv"
	)
	status_rows = _read_csv_rows_lenient(base / "data" / "processed" / f"league_status_{date_str}.csv") + _read_csv_rows_lenient(
		base / "source_artifacts" / "data" / "processed" / f"league_status_{date_str}.csv"
	)

	fingerprints: dict[tuple[str, str], str] = {}
	for home, away in matchups:
		team_set = {home, away}
		injuries_slice = [row for row in injuries_rows if _row_team_tricode(row) in team_set]
		status_slice = [row for row in status_rows if _row_team_tricode(row) in team_set]
		fingerprints[(home, away)] = _hash_json_value({"injuries": injuries_slice, "status": status_slice})
	return fingerprints


#: Sport -> the CLI module whose `fetch-injuries` the lineup check runs (the keys are also the sport list).
_LINEUP_INJURY_FETCH_PACKAGES = {
	"nba": "syndicate.features.nba.source_cli.cli",
	"wnba": "syndicate.features.wnba.source_cli.cli",
}


def _event_sim_force_window_minutes() -> int:
	raw = str(os.environ.get("SYNDICATE_EVENT_SIM_FORCE_WINDOW_MINUTES") or "").strip()
	try:
		value = int(raw or 30)
	except Exception:
		value = 30
	return max(0, value)


def _any_gated_sport_event_within_force_window(date_str: str, *, now_epoch: float) -> bool:
	# Schedule-aware replacement for the retired GHA pipeline's per-event
	# "forceWithinMinutes" policy: near a scheduled tip-off, re-check the
	# lineup/injury fingerprint on every tick instead of waiting out the
	# normal interval, so a late scratch isn't missed for up to 30 minutes.
	# This only tightens *how often we check* -- it doesn't force a resim by
	# itself; _should_force_sim_rerun still only returns True when the
	# fingerprint (or date) actually changed.
	window_minutes = _event_sim_force_window_minutes()
	if window_minutes <= 0:
		return False
	for sport in _LINEUP_INJURY_FETCH_PACKAGES:
		try:
			events = fetch_schedule_for_date(sport, date_str)
			if events_starting_within(events, now_epoch=now_epoch, window_minutes=window_minutes):
				return True
		except Exception:
			continue
	return False


# Side channel for _run_live_refresh_tick to learn WHICH sport(s) actually
# changed on the most recent _should_force_sim_rerun call, without changing
# that function's plain-bool contract -- ~18 existing tests mock it directly
# with return_value=True/False and must keep working unchanged. Populated as
# a side effect; a caller that only cares about the bool never needs this.
_LAST_LINEUP_INJURY_CHANGED_SPORTS: set[str] = set()

# WNBA-only per-matchup counterpart, isolated from the sport-level channel
# above deliberately -- generalizing this to also cover NBA would be a
# bigger, riskier diff than an isolated side channel a WNBA-blind code path
# can't be affected by, and this file already caused two incidents tonight
# (an OOM crash and a WNBA-candidates-zeroed bug). None means "unscoped" --
# no prior per-matchup record to diff against, the diff failed, or wnba
# didn't change at all this tick -- which correctly means "resim the whole
# slate," matching the fails-open posture used throughout.
_LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS: set[tuple[str, str]] | None = None


def _last_wnba_lineup_injury_changed_matchups() -> set[tuple[str, str]] | None:
	return set(_LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS) if _LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS is not None else None


def _wnba_only_matchups_arg_from_changed(changed: set[tuple[str, str]] | None) -> str | None:
	# End of the staged rollout referenced above: None or empty means "don't
	# know which game(s) changed" (first-seen date, diff failed, or the
	# sport-level hash moved without a decomposable per-game difference) --
	# stays unscoped, matching today's existing behavior exactly (no
	# --only-matchups means smart-sim's own per-game file check still skips
	# every game with an existing artifact, same as before this wiring).
	# Deliberately never falls back to --smart-sim-overwrite here: that nukes
	# the whole date's smart-sim artifacts and is the exact whole-slate-
	# every-trigger cost this scoping mechanism exists to avoid.
	if not changed:
		return None
	return ",".join(f"{home}-{away}" for home, away in sorted(changed))


def _last_wnba_matchup_lineup_check_path() -> Path:
	return _meta_dir() / "last_wnba_matchup_lineup_check.json"


def _read_last_wnba_matchup_lineup_check() -> dict[str, Any]:
	payload = read_json_file(_last_wnba_matchup_lineup_check_path())
	return payload if isinstance(payload, dict) else {}


def _record_wnba_matchup_lineup_check(epoch: float, date_str: str, fingerprints: dict[tuple[str, str], str]) -> None:
	# Tuple keys serialized as "HOME-AWAY" strings -- same hyphen convention
	# as the --only-matchups/--wnba-only-matchups CLI flags (Phase 1), and
	# JSON can't hold tuple keys anyway.
	write_json_file(
		_last_wnba_matchup_lineup_check_path(),
		{
			"epoch": epoch,
			"date": date_str,
			"fingerprints": {f"{home}-{away}": value for (home, away), value in fingerprints.items()},
			"recordedAt": _utc_now(),
		},
	)


def _should_force_sim_rerun(*, now_epoch: float, date_str: str) -> bool:
	global _LAST_LINEUP_INJURY_CHANGED_SPORTS
	global _LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS
	interval = _lineup_check_interval_seconds()
	last = _read_last_lineup_check()
	last_epoch = float(last.get("epoch") or 0.0)
	last_date = str(last.get("date") or "")
	within_tip_off_window = _any_gated_sport_event_within_force_window(date_str, now_epoch=now_epoch)
	if not within_tip_off_window and last_epoch > 0.0 and last_date == date_str and (now_epoch - last_epoch) < interval:
		return False
	for sport, cli_module in _LINEUP_INJURY_FETCH_PACKAGES.items():
		_fetch_injuries(sport, date_str, cli_module=cli_module)
	current_fingerprints = {
		"nba": _nba_lineup_injury_fingerprint(date_str),
		"wnba": _wnba_lineup_injury_fingerprint(date_str),
	}
	stored_fingerprints = last.get("fingerprints") if isinstance(last.get("fingerprints"), dict) else {}
	is_new_date = last_date != date_str
	changed_sports = {
		sport
		for sport in current_fingerprints
		if is_new_date or current_fingerprints.get(sport) != stored_fingerprints.get(sport)
	}
	# A new date marks every sport "changed" above so the resim-forcing
	# behavior (changed_sports/the return value) correctly rechecks
	# everything on day rollover -- but that's not a real injury/lineup news
	# event, so it must not feed the board-callout signal below, or every
	# sport would get falsely tagged "news-driven" once per day regardless
	# of whether anything actually happened.
	genuinely_changed_sports = {
		sport
		for sport in current_fingerprints
		if not is_new_date and current_fingerprints.get(sport) != stored_fingerprints.get(sport)
	}
	_LAST_LINEUP_INJURY_CHANGED_SPORTS = changed_sports

	# WNBA per-matchup narrowing: only worth computing when the sport-level
	# hash above actually moved (also naturally skips this on every
	# unchanged tick, keeping the added cost near-zero). Exception-swallowed
	# so a failure here can never break the plain-bool contract this
	# function has always had.
	_LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS = None
	if "wnba" in changed_sports:
		try:
			current_matchup_fp = _wnba_lineup_injury_fingerprint_by_game(date_str)
			last_matchup_record = _read_last_wnba_matchup_lineup_check()
			stored_matchup_fp_raw = (
				last_matchup_record.get("fingerprints") if str(last_matchup_record.get("date") or "") == date_str else None
			)
			if not isinstance(stored_matchup_fp_raw, dict):
				# No prior per-matchup record for today (first time seen,
				# date rollover, or pre-migration gap) -- don't know WHICH
				# game(s) changed, so stay unscoped (whole-slate resim),
				# same posture MLB's _mlb_daily_sim_decision takes when
				# stored_fingerprints isn't a dict.
				_LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS = None
			else:
				stored_matchup_fp = {
					tuple(key.split("-", 1)): value for key, value in stored_matchup_fp_raw.items() if "-" in key
				}
				_LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS = {
					matchup
					for matchup, current_hash in current_matchup_fp.items()
					if stored_matchup_fp.get(matchup) != current_hash
				}
			_record_wnba_matchup_lineup_check(now_epoch, date_str, current_matchup_fp)
			# Staged rollout (see the WNBA single-game sim scoping plan): this
			# is observation-only for now -- logged so production behavior
			# can be watched over a real slate before _run_live_refresh_tick
			# is wired to actually pass this through to launch_refresh_run.
			print(
				f"[live_refresh_loop] WNBA_MATCHUP_FINGERPRINT_DIFF "
				f"changed={sorted(_LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS) if _LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS is not None else None} "
				f"total_matchups={len(current_matchup_fp)}",
				flush=True,
			)
		except Exception:
			_LAST_WNBA_LINEUP_INJURY_CHANGED_MATCHUPS = None

	_record_lineup_check(now_epoch, date_str, current_fingerprints)
	if genuinely_changed_sports:
		_record_lineup_injury_change_epochs(genuinely_changed_sports, now_epoch=now_epoch)
	return bool(changed_sports)


def _last_lineup_injury_changed_sports() -> set[str]:
	return set(_LAST_LINEUP_INJURY_CHANGED_SPORTS)


def _lineup_injury_change_epochs_path() -> Path:
	return _meta_dir() / "last_lineup_injury_change_epochs.json"


def _read_lineup_injury_change_epochs() -> dict[str, float]:
	payload = read_json_file(_lineup_injury_change_epochs_path())
	changed_at_epoch = payload.get("changed_at_epoch") if isinstance(payload, dict) else None
	if not isinstance(changed_at_epoch, dict):
		return {}
	result: dict[str, float] = {}
	for sport, epoch in changed_at_epoch.items():
		if isinstance(epoch, (int, float)) and not isinstance(epoch, bool):
			result[str(sport)] = float(epoch)
	return result


def _record_lineup_injury_change_epochs(changed_sports: set[str], *, now_epoch: float) -> None:
	if not changed_sports:
		return
	existing = _read_lineup_injury_change_epochs()
	existing.update({sport: now_epoch for sport in changed_sports})
	write_json_file(_lineup_injury_change_epochs_path(), {"changed_at_epoch": existing, "recordedAt": _utc_now()})


def _news_triggered_window_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_INTELLIGENCE_NEWS_TRIGGERED_WINDOW_SECONDS") or "").strip()
	try:
		value = int(raw or 3600)
	except Exception:
		value = 3600
	return max(60, value)


def sports_with_recent_lineup_injury_change(*, now_epoch: float | None = None, within_seconds: int | None = None) -> set[str]:
	# Cross-process read of plan item 1F0's deferred board callout signal:
	# which sport(s) had a detected injury/lineup fingerprint change recently
	# enough that a candidate whose line/projection just moved should say so
	# distinctly ("news-driven"), instead of looking like an ordinary
	# market-driven move. _LAST_LINEUP_INJURY_CHANGED_SPORTS above is an
	# in-memory, single-tick, single-process signal (live-odds-worker); this
	# persists the epoch of each sport's last detected change to disk so the
	# board-building/scoring code (a different process/container) can ask
	# "was this recent enough to still matter" independently of exactly when
	# the tick that detected it ran.
	resolved_now = now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp()
	resolved_window = within_seconds if within_seconds is not None else _news_triggered_window_seconds()
	epochs = _read_lineup_injury_change_epochs()
	return {sport for sport, changed_epoch in epochs.items() if 0.0 <= (resolved_now - changed_epoch) <= resolved_window}


# ---------------------------------------------------------------------------
# MLB daily sim: the one piece of the retired GHA daily-update pipeline that
# has no equivalent on the always-on worker path today (NBA/WNBA prediction
# generation already runs here; MLB's vendored Monte Carlo sim did not).
# Gated behind SYNDICATE_ENABLE_MLB_DAILY_SIM_TRIGGER (default off) for a
# dark-launch/shadow rollout alongside the still-running GHA pipeline.
# ---------------------------------------------------------------------------

def _mlb_daily_sim_enabled() -> bool:
	return _env_bool("SYNDICATE_ENABLE_MLB_DAILY_SIM_TRIGGER", default=False)


def _mlb_sim_check_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_CHECK_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 600)
	except Exception:
		value = 600
	return max(60, value)


def _mlb_sim_fingerprint_min_gap_seconds() -> int:
	"""Minimum gap between FINGERPRINT-triggered MLB re-sims. 0 disables.

	Lane `mlb-sim-retrigger-churn`, 2026-09-17. The check interval above paces
	how often we LOOK; it cannot pace how often we LAUNCH, because a run takes
	~15 min and the first check after it always finds some change somewhere
	across a 15-game slate. Measured on refresh-worker over 12 h: 19
	`fingerprint_change` runs, back to back from 20:10Z to 23:04Z, 44% of the
	worker's wall time -- and the memory guard refused the board 31 times while
	they ran.

	A run's cost does not scale with its scope, which is why a gap is the right
	lever and a narrower fingerprint is not: re-simming ONE game took 14.9 min,
	five games 15.8 (read from the runs' own `--only-game-pks`). Changes that
	arrive inside the gap are not lost -- the decision keeps the old stored
	fingerprints, so they accumulate and fire together once it expires, at no
	extra cost per game.

	Deliberately a NEW knob with a code default rather than a larger
	SYNDICATE_MLB_SIM_CHECK_INTERVAL_SECONDS: that one is pinned in render.yaml,
	so changing it durably means a render.yaml push and a blueprint sync across
	all three services, and it would also throttle the join-mismatch and
	board-missing triggers, which repair a broken board and should stay prompt.
	The tip-off-window re-sim is unaffected either way: it returns before any of
	this is consulted.
	"""
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_FINGERPRINT_MIN_GAP_SECONDS") or "").strip()
	try:
		value = int(raw) if raw else 3600
	except Exception:
		value = 3600
	return max(0, value)


# SYNDICATE_MLB_SIM_TIMEOUT_SECONDS is read where it is actually enforced --
# scripts/run_mlb_daily_sim_job.py's _timeout_seconds(), which passes it to
# subprocess.run() and kills a hung sim. A duplicate reader used to live here
# and was never called by anything, which made the var look wired up when
# nothing enforced it; the only real ceiling was the stale-pointer
# _MLB_SIM_MAX_RUNTIME_SECONDS below, and that is a different concept (when to
# stop trusting a "running" record, not when to kill the child).


def _mlb_sim_count() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_COUNT") or "").strip()
	try:
		value = int(raw or 1000)
	except Exception:
		value = 1000
	return max(1, value)


def _mlb_sim_workers() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_WORKERS") or "").strip()
	try:
		value = int(raw or 2)
	except Exception:
		value = 2
	return max(1, value)


def _last_mlb_sim_check_path() -> Path:
	return _meta_dir() / "last_mlb_sim_check.json"


def _read_last_mlb_sim_check() -> dict[str, Any]:
	payload = read_json_file(_last_mlb_sim_check_path())
	return payload if isinstance(payload, dict) else {}


def _record_mlb_sim_check(epoch: float, date_str: str, fingerprints: dict[str, str], *, launched: bool) -> None:
	# Schema note: this used to store a single "fingerprint" string (one hash
	# for the whole slate). Now stores "fingerprints", a {game_pk: hash} dict,
	# so a per-game diff is possible. See _mlb_daily_sim_decision's migration
	# handling for reading old-schema records left over from before this.
	write_json_file(
		_last_mlb_sim_check_path(),
		{"epoch": epoch, "date": date_str, "fingerprints": dict(fingerprints), "launched": bool(launched), "recordedAt": _utc_now()},
	)


def _mlb_tip_off_simmed_path() -> Path:
	return _meta_dir() / "mlb_tip_off_simmed.json"


def _read_mlb_tip_off_simmed(date_str: str) -> set[str]:
	"""Games that have already had their one forced tip-off sim, for *date_str*.

	Date-scoped rather than accumulating: a stored record for a different date
	reads as empty, so the set clears itself on rollover with no sweep. Kept in
	its own file rather than folded into last_mlb_sim_check.json because that
	record is rewritten by the fingerprint path on its own cadence, and losing
	the tip-off marks to an unrelated write would silently restore the old
	resim-every-tick behaviour.

	Fails OPEN (empty set) on any read problem: an unreadable marker means we
	resim a game once more than needed, which is the same cost as today. The
	opposite failure -- wrongly believing a game was already simmed -- would
	skip the late-scratch check this trigger exists for.
	"""
	payload = read_json_file(_mlb_tip_off_simmed_path())
	if not isinstance(payload, dict) or str(payload.get("date") or "") != str(date_str):
		return set()
	pks = payload.get("game_pks")
	if not isinstance(pks, list):
		return set()
	return {str(pk).strip() for pk in pks if str(pk or "").strip()}


def _record_mlb_tip_off_simmed(date_str: str, game_pks: Any) -> None:
	"""Union the freshly-simmed games into the marker. Never raises."""
	try:
		if not isinstance(game_pks, (list, tuple, set)):
			return
		fresh = {str(pk).strip() for pk in game_pks if str(pk or "").strip()}
		if not fresh:
			return
		merged = sorted(_read_mlb_tip_off_simmed(date_str) | fresh)
		write_json_file(
			_mlb_tip_off_simmed_path(),
			{"date": str(date_str), "game_pks": merged, "recordedAt": _utc_now()},
		)
	except Exception:
		pass


def _mlb_daily_summary_path(date_str: str) -> Path:
	date_slug = date_str.replace("-", "_")
	return data_root() / "mlb_source" / "source_artifacts" / "data" / "daily" / f"daily_summary_{date_slug}.json"


# ---------------------------------------------------------------------------
# Cold-start batching. tip_off_window/fingerprint_change/join_mismatch already
# scope their runs to the affected game(s) via --only-game-pks; the remaining
# full-slate paths (first_appearance, and the one-time "no stored
# fingerprints" case) deliberately passed no game_pks, meaning one process
# simulated the entire ~15-game slate at _mlb_sim_count() sims each. That is
# the run that OOM-killed the 2GB worker on 2026-07-25. Rather than introduce
# a second mechanism, this splits the cold start into successive batches fed
# through the SAME --only-game-pks path the scoped triggers already use.
# ---------------------------------------------------------------------------

# DEFAULT 0 = OFF, deliberately. The batching below is correct and tested, but
# it cannot be turned on until vendor/mlb_bettingv2/tools/daily_update.py stops
# truncating the daily summary on a scoped run: non-targeted games hit
# `continue` at daily_update.py:6814 BEFORE `outputs.append(record)` (:7756),
# so summary["outputs"] (:7787) ends up containing only the targeted games.
# syndicate/features/mlb/cards.py:4629 builds the whole board from that key,
# so every scoped resim currently drops the rest of the slate off the board --
# which also looks like the real mechanism behind the long-standing
# "board count swings 184 -> 10" flakiness. Batching the cold start would fire
# that bug on every batch. Flip this to 4 (or set
# SYNDICATE_MLB_SIM_MAX_GAMES_PER_RUN) only after preserved_non_targeted_games
# is merged back into summary["outputs"].
_MLB_SIM_MAX_GAMES_PER_RUN_DEFAULT = 0


def _mlb_sim_max_games_per_run() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_MAX_GAMES_PER_RUN") or "").strip()
	try:
		if raw:
			# 0 (or negative) restores the old unscoped whole-slate behavior,
			# kept as an escape hatch for a bigger container.
			return max(0, int(raw))
	except Exception:
		pass
	return _MLB_SIM_MAX_GAMES_PER_RUN_DEFAULT


def _mlb_sim_coldstart_progress_path() -> Path:
	return _meta_dir() / "mlb_sim_coldstart_progress.json"


def _read_mlb_sim_coldstart_progress(date_str: str) -> list[str]:
	payload = read_json_file(_mlb_sim_coldstart_progress_path())
	if not isinstance(payload, dict) or str(payload.get("date") or "") != date_str:
		return []
	attempted = payload.get("attempted_game_pks")
	if not isinstance(attempted, list):
		return []
	return [str(item).strip() for item in attempted if str(item or "").strip()]


def _record_mlb_sim_coldstart_batch(date_str: str, attempted_game_pks: list[str]) -> None:
	write_json_file(
		_mlb_sim_coldstart_progress_path(),
		{"date": date_str, "attempted_game_pks": sorted(set(attempted_game_pks)), "updatedAt": _utc_now()},
	)


def _next_mlb_sim_coldstart_batch(date_str: str, events: list[ScheduleEvent]) -> list[str]:
	"""Next slice of the slate to cold-start sim, or [] to mean "whole slate"
	when batching is disabled.

	Tracks only what has been ATTEMPTED, never what succeeded -- the summary
	artifact is written once at the end of a full run, so there is no
	per-batch success signal to read here. A batch that dies mid-run is
	therefore not retried immediately; once every game has been attempted the
	progress resets and the next pass picks them up again. That keeps a
	genuinely broken slate from spinning at full speed while still converging,
	and the existing _mlb_recent_sim_attempt_within_backoff cooldown paces the
	batches apart.
	"""
	batch_size = _mlb_sim_max_games_per_run()
	if batch_size <= 0:
		return []
	all_game_pks = sorted({str(event.event_id).strip() for event in events if str(event.event_id or "").strip()})
	if not all_game_pks or len(all_game_pks) <= batch_size:
		return []
	attempted = set(_read_mlb_sim_coldstart_progress(date_str))
	remaining = [game_pk for game_pk in all_game_pks if game_pk not in attempted]
	if not remaining:
		# Full pass finished without producing a summary -- start over rather
		# than wedging on a slate we can never mark complete.
		attempted = set()
		remaining = all_game_pks
	batch = remaining[:batch_size]
	_record_mlb_sim_coldstart_batch(date_str, sorted(attempted | set(batch)))
	return batch


_MLB_SIM_ATTEMPT_BACKOFF_SECONDS = 180

# Confirmed live 2026-07-25: re-enabling SYNDICATE_ENABLE_MLB_DAILY_SIM_TRIGGER
# on a container already sitting at ~1.1GB of its 2GB limit OOM-killed the
# worker within ~40s of boot, three times in a row. The backoff above only
# spaces the retries out; it does nothing to make the run fit. This is the
# missing half: refuse to launch at all unless there is genuinely enough
# headroom for the sim subprocess, measured from cgroups rather than assumed.
# Same helper the intelligence-state pipeline and the odds-refresh gate use.
_MLB_SIM_MIN_MEMORY_HEADROOM_BYTES_DEFAULT = 900 * 1024 * 1024


def _mlb_sim_min_memory_headroom_bytes() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_MIN_MEMORY_HEADROOM_MB") or "").strip()
	try:
		if raw:
			return max(0, int(raw)) * 1024 * 1024
	except Exception:
		pass
	return _MLB_SIM_MIN_MEMORY_HEADROOM_BYTES_DEFAULT


def _mlb_sim_memory_headroom_snapshot() -> dict[str, Any] | None:
	try:
		from syndicate.features.shared.memory_observability import memory_headroom_snapshot

		return memory_headroom_snapshot(_mlb_sim_min_memory_headroom_bytes())
	except Exception:
		return None


def _mlb_recent_sim_attempt_within_backoff(date_str: str) -> bool:
	# _mlb_daily_sim_decision's "first_appearance" branch only checks whether
	# the summary artifact exists -- that file is written when a sim run
	# *finishes*, not when it starts. If the container gets OOM-killed (or
	# otherwise dies) mid-run, the summary never gets written, so every
	# restart sees the same missing-summary state and immediately relaunches
	# the same full, unscoped (all games) 1000-sim job -- which can itself
	# take long enough to contribute to another OOM before finishing. That's
	# a self-reinforcing crash loop with zero cooldown between attempts.
	# This reads a marker dedicated to backoff tracking, NOT the active-run
	# pointer (_mlb_sim_active_pointer_path): _mlb_daily_sim_process_still_running
	# runs before this check on every call and clears that pointer to {} the
	# moment it confirms the previous process is dead (correct for its own
	# purpose -- don't let a stale pointer block future runs forever) -- but
	# that means by the time a crashed run reaches this branch, the active
	# pointer has *already* been wiped by the very liveness check that ran
	# moments earlier, making a backoff read of it always empty in exactly
	# the crash-loop case this function exists to catch. The last-attempt
	# marker is written at the same moment as the active pointer but nothing
	# else ever clears it, so it survives that liveness check intact.
	try:
		meta = read_json_file(_mlb_sim_last_attempt_marker_path())
	except Exception:
		return False
	if not isinstance(meta, dict) or not meta:
		return False
	if str(meta.get("date") or "") != date_str:
		return False
	started_at = str(meta.get("started_at") or "")
	try:
		started_dt = datetime.fromisoformat(started_at.replace("Z", "+00:00")) if started_at else None
	except Exception:
		started_dt = None
	if started_dt is None:
		return False
	age_seconds = (datetime.now(timezone.utc) - started_dt).total_seconds()
	return 0.0 <= age_seconds < _MLB_SIM_ATTEMPT_BACKOFF_SECONDS


def _read_json_file_lenient(path: Path) -> Any | None:
	try:
		if not path.exists() or not path.is_file():
			return None
		return json.loads(path.read_text(encoding="utf-8"))
	except Exception:
		return None


def _hash_json_value(value: Any) -> str:
	try:
		encoded = json.dumps(value, sort_keys=True, default=str).encode("utf-8")
	except Exception:
		encoded = repr(value).encode("utf-8", errors="replace")
	return hashlib.sha256(encoded).hexdigest()


def _mlb_sim_fingerprint_includes_odds_prices() -> bool:
	# Escape hatch to restore the pre-#48 behaviour if some artifact turns out
	# to bake prices at sim time after all.
	return _env_bool("SYNDICATE_MLB_SIM_FINGERPRINT_INCLUDE_ODDS_PRICES", default=False)


def _mlb_sim_odds_fingerprint_slice(rows: list[dict[str, Any]]) -> list[Any]:
	"""Reduce a game's odds rows to what a RESIM should react to.

	#48. The gate hashed these rows verbatim and so fired on essentially every
	odds refresh -- measured triggering roughly every 10 minutes all day on
	2026-07-24, exactly matching _mlb_sim_check_interval_seconds, which is the
	signature of "the hash flips every time we look".

	The key question is what a simulation's inputs actually ARE, and the
	answer is in daily_update.py's own summary row: game_pk, teams,
	starter_names, per-segment win probabilities, run distributions, HR and
	prop likelihoods. No odds. No prices. No edges. Prices are joined to sim
	output at READ time by the market board (join_odds_to_sim), so a price
	move is already reflected on the board without re-running anything.

	So a price move cannot change a single value the sim produces, and three
	things are excluded here, none of them a simulation input:

	- prices (*_odds). Removed outright rather than rounded. Bucketing was
	  tried first and is only probabilistic -- a -125 -> -128 tick still
	  crosses a bucket boundary -- which treats a design question as a tuning
	  knob. Exclusion makes the behaviour deterministic and testable.
	- bookmaker identity. _best_bookmaker_game_lines picks a book by market
	  coverage, so the winner rotates as books post and pull markets. A book
	  swap quoting the same lines is not news to the sim.
	- row ordering. Rows came off the artifact in file order, which is not
	  guaranteed stable, so an identical set of odds in a different order
	  flipped the hash by itself.

	LINE values (spread/total points) are KEPT and exact. A total moving
	8.5 -> 9 changes what is being bet and legitimately warrants a resim, and
	it is also what the prop/target artifacts key off.
	"""
	include_prices = _mlb_sim_fingerprint_includes_odds_prices()
	reduced: list[Any] = []
	for row in rows:
		if not isinstance(row, dict):
			continue
		markets = row.get("markets") if isinstance(row.get("markets"), dict) else {}
		markets_slice: dict[str, Any] = {}
		for market_name, market in sorted(markets.items()):
			if not isinstance(market, dict):
				continue
			entry: dict[str, Any] = {}
			for field, value in sorted(market.items()):
				if field.endswith("_odds") and not include_prices:
					continue
				entry[field] = value
			markets_slice[str(market_name)] = entry
		reduced.append(markets_slice)
	# Deterministic order so an unchanged set of odds always hashes the same.
	reduced.sort(key=lambda item: json.dumps(item, sort_keys=True, default=str))
	return reduced


def _mlb_injuries_artifact_path(date_str: str) -> Path:
	date_slug = date_str.replace("-", "_")
	return data_root() / "mlb_source" / "source_artifacts" / "data" / "daily" / f"mlb_injuries_{date_slug}.json"


def _mlb_lineup_state_artifact_path(date_str: str) -> Path:
	date_slug = date_str.replace("-", "_")
	return data_root() / "mlb_source" / "source_artifacts" / "data" / "daily" / f"mlb_lineup_state_{date_slug}.json"


def _fetch_mlb_lineup_state(date_str: str) -> bool:
	"""Refresh posted-lineup/probable-pitcher state INDEPENDENTLY of the sim.

	The counterpart to `_fetch_mlb_injuries`, and the fix for the circular
	dependency in the fingerprint's lineup input: until now the only writer of
	lineup data was `daily_update.py` -- the run the fingerprint is meant to
	trigger -- so a posted lineup could not move the fingerprint that would
	cause it to be read. See mlb_lineup_state.py's module docstring and
	docs/ai_context/audit_sim_invalidation_rules.md.

	Best-effort, exactly like the injuries fetch: a failure leaves whatever
	state is already on disk and never blocks the sim decision. It must NOT
	write an empty payload on failure -- an empty games map is
	indistinguishable from "lineups not posted yet" and would read as a real
	lineup retraction, moving the fingerprint the wrong way.
	"""
	try:
		from syndicate.features.shared.mlb_lineup_state import fetch_mlb_lineup_state

		payload = fetch_mlb_lineup_state(date_str)
		if not isinstance(payload, dict) or not payload.get("games"):
			return False
		write_json_file(_mlb_lineup_state_artifact_path(date_str), payload)
		print(
			f"[live_refresh_loop] MLB_LINEUP_STATE date={date_str} "
			f"games={payload.get('games_total')} posted={payload.get('games_with_posted_lineups')}",
			flush=True,
		)
		return True
	except Exception as exc:
		print(f"[live_refresh_loop] MLB_LINEUP_STATE_FAILED date={date_str} {type(exc).__name__}: {exc}", flush=True)
		return False


def _fetch_mlb_injuries(date_str: str, *, timeout_s: float = 60.0) -> bool:
	# MLB's counterpart to _fetch_injuries above (NBA/WNBA) -- isolated in its
	# own subprocess for the same reason (fetch_mlb_injuries.py mirrors
	# fetch_mlb_live_game_pks_for_date.py's pattern) since MLB has no
	# dedicated vendored injury-fetch CLI the way NBA/WNBA's packages do.
	# Before this, an injury/scratch not yet reflected in the posted lineup
	# artifact (lineups_last_known_by_team.json) went undetected between sim
	# runs -- MLB's fingerprint had no injury-report input at all.
	helper = REPO_ROOT / "scripts" / "fetch_mlb_injuries.py"
	if not helper.exists():
		return False
	python_exe = sys.executable if (sys.executable and Path(sys.executable).exists()) else "python"
	try:
		result = subprocess.run(
			[python_exe, str(helper), "--date", date_str],
			cwd=str(REPO_ROOT),
			capture_output=True,
			text=True,
			timeout=timeout_s,
		)
		if result.returncode != 0:
			return False
		payload = json.loads(result.stdout or "{}")
		if not isinstance(payload, dict) or not isinstance(payload.get("teams"), dict):
			return False
	except Exception:
		return False
	write_json_file(_mlb_injuries_artifact_path(date_str), payload)
	return True


def _mlb_sim_input_fingerprint_by_game(date_str: str, events: list[ScheduleEvent]) -> dict[str, str]:
	# Was a single whole-file-hash blob covering all 3 sources at once (see
	# git history) -- told you THAT something changed, never WHICH game, so
	# every fingerprint_change trigger resimmed the entire day's slate. This
	# slices each source down to one game's inputs so only the actually-
	# changed game(s) need resimming.
	root = data_root() / "mlb_source" / "source_artifacts" / "data"
	date_slug = date_str.replace("-", "_")
	lineups_doc = _read_json_file_lenient(root / "daily" / "lineups_last_known_by_team.json")
	if not isinstance(lineups_doc, dict):
		lineups_doc = {}
	odds_doc = _read_json_file_lenient(root / "market" / "oddsapi" / f"oddsapi_game_lines_{date_slug}.json")
	odds_games = odds_doc.get("games") if isinstance(odds_doc, dict) and isinstance(odds_doc.get("games"), list) else []
	overrides_doc = _read_json_file_lenient(root / "manager" / "probable_pitcher_overrides.json")
	overrides_for_date = overrides_doc.get(date_str) if isinstance(overrides_doc, dict) else None
	if not isinstance(overrides_for_date, dict):
		overrides_for_date = {}
	injuries_doc = _read_json_file_lenient(_mlb_injuries_artifact_path(date_str))
	injuries_by_team = injuries_doc.get("teams") if isinstance(injuries_doc, dict) else None
	if not isinstance(injuries_by_team, dict):
		injuries_by_team = {}
	# The independently-refreshed lineup input. Keyed by gamePk, which IS
	# event.event_id, so unlike lineups_last_known_by_team.json (keyed by numeric
	# team id) this needs no id resolution and has no degraded whole-file
	# fallback -- a game either has a slice or hashes the stable empty shape.
	lineup_state_doc = _read_json_file_lenient(_mlb_lineup_state_artifact_path(date_str))

	odds_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
	for row in odds_games:
		if isinstance(row, dict):
			key = (str(row.get("home_team") or "").strip(), str(row.get("away_team") or "").strip())
			odds_by_pair.setdefault(key, []).append(row)

	fingerprints: dict[str, str] = {}
	for event in events:
		game_pk = str(event.event_id or "").strip()
		if not game_pk:
			continue
		if event.home_team_id is not None and event.away_team_id is not None:
			lineup_slice: Any = {
				"home": lineups_doc.get(str(event.home_team_id)),
				"away": lineups_doc.get(str(event.away_team_id)),
			}
		else:
			# Degraded fallback (team ids not resolvable, e.g. a schedule
			# fetch that predates this deploy still cached): fall back to the
			# WHOLE lineups file for just this game -- over-inclusive (may
			# flag this game "changed" when a different team's lineup moved)
			# but never under-inclusive, and still scoped to one game rather
			# than today's whole-slate behavior.
			lineup_slice = {"__whole_file__": lineups_doc}
		if event.home_team_id is not None and event.away_team_id is not None:
			injuries_slice: Any = {
				"home": injuries_by_team.get(str(event.home_team_id)),
				"away": injuries_by_team.get(str(event.away_team_id)),
			}
		else:
			# Same degraded fallback as lineups above: over-inclusive, never
			# under-inclusive.
			injuries_slice = {"__whole_file__": injuries_by_team}
		# Reduced rather than verbatim (#48): see
		# _mlb_sim_odds_fingerprint_slice for why hashing raw odds rows made
		# this fire on nearly every refresh.
		odds_slice = _mlb_sim_odds_fingerprint_slice(odds_by_pair.get((event.home, event.away), []))
		override_slice = overrides_for_date.get(game_pk, {})
		try:
			from syndicate.features.shared.mlb_lineup_state import lineup_slice_for_game

			posted_slice: Any = lineup_slice_for_game(lineup_state_doc, game_pk)
		except Exception:
			# Never let this input break the fingerprint that already works.
			# A constant on failure keeps the hash stable rather than jittering.
			posted_slice = {"unavailable": True}
		fingerprints[game_pk] = _hash_json_value(
			{
				"lineups": lineup_slice,
				"odds": odds_slice,
				"overrides": override_slice,
				"injuries": injuries_slice,
				"posted_lineups": posted_slice,
			}
		)
	return fingerprints


def _mlb_join_mismatch_game_pks(date_str: str) -> list[str]:
	# Phase 4 of the Layer 1 plan: the market board's odds<->sim join
	# (market_inventory.join_odds_to_sim) already detects a needs-resim
	# mismatch directly from the current odds/sim data itself -- a probable
	# pitcher swap the fingerprint diff below might not catch if the
	# lineups/overrides artifacts lag behind the odds feed. This is purely
	# additive on top of that existing mechanism, so any failure here must
	# never break the fingerprint-based trigger that already works.
	try:
		from syndicate.features.mlb.cards import mlb_needs_resim_game_pks

		return mlb_needs_resim_game_pks(date_str)
	except Exception:
		return []


def _mlb_board_missing_game_pks(date_str: str, known_game_pks: set[str]) -> list[str]:
	# Confirmed live 2026-08-02: a 15-game slate had current_fingerprints for
	# all 15 games, but the daily summary's outputs only covered 7 -- the other
	# 8 never got an initial sim (e.g. an early coldstart run whose own market
	# read only saw a subset of the slate as ready). None of the existing
	# triggers ever catch this: fingerprint_change only fires on a HASH DIFF
	# against the last *recorded* value, and _record_mlb_sim_check stores a
	# fingerprint for every scheduled game on every tick regardless of whether
	# that game's sim actually ran or landed on the board -- so once a missing
	# game's fingerprint has been recorded once, an unchanged market for it
	# never diffs again, and it stays off the board forever. join_mismatch
	# only looks at rows the market board actually built, which requires sim
	# coverage to exist in the first place. This trigger is the direct
	# complement: compare the schedule's known game pks against what the board
	# itself will render (_games_from_daily_summary, the same function
	# syndicate/features/mlb/cards.py uses to build the live board) and force
	# a resim for anything genuinely absent. Best-effort like the other
	# additive triggers -- any failure here must never break the
	# fingerprint-based trigger that already works.
	if not known_game_pks:
		return []
	try:
		summary = read_json_file(_mlb_daily_summary_path(date_str))
		if not isinstance(summary, dict):
			return []
		from syndicate.features.mlb.cards import _games_from_daily_summary

		games = _games_from_daily_summary(summary)
		board_game_pks = {str(game.get("gamePk") or "").strip() for game in games if isinstance(game, dict)}
		return sorted(pk for pk in known_game_pks if pk and pk not in board_game_pks)
	except Exception:
		return []


def _mlb_props_regen_marker_path() -> Path:
	return _meta_dir() / "last_mlb_props_regen_attempt.json"


def _mlb_props_regen_cooldown_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_PROPS_REGEN_COOLDOWN_SECONDS") or "").strip()
	try:
		value = int(raw or 3600)
	except Exception:
		value = 3600
	return max(60, value)


def _mlb_top_props_candidate_total(payload: dict[str, Any]) -> int:
	total = 0
	groups = payload.get("groups") if isinstance(payload, dict) else None
	if not isinstance(groups, dict):
		return 0
	for group in groups.values():
		if not isinstance(group, dict):
			continue
		summary = group.get("summary")
		if isinstance(summary, dict):
			try:
				total += int(summary.get("candidateCount") or 0)
			except (TypeError, ValueError):
				continue
	return total


def _oddsapi_snapshot_entry_count(payload: Any, key: str) -> int:
	if not isinstance(payload, dict):
		return 0
	entries = payload.get(key)
	return len(entries) if isinstance(entries, dict) else 0


def _mlb_oddsapi_props_snapshot_has_entries(path: Path, key: str) -> bool:
	"""Are today's OddsAPI prop lines on this box yet?

	Reads the FILESYSTEM first, on purpose, and this is the whole fix for
	`#419`. The module-level `read_json_file` is `refresh_state_store`'s, and
	`_keyvalue_backed()` routes every path that doesn't contain
	`migration_runs/` to Redis with **no filesystem fallback** -- a missing key
	comes back as `(None, True)`, i.e. "confirmed absent, read succeeded".
	These snapshots are never written there: the producer is
	`vendor/mlb_bettingv2/tools/oddsapi/fetch_daily_oddsapi_markets.py`'s
	`_write_json`, a plain `tmp.write_text()` + `replace()` onto the mounted
	disk. Writer filesystem, reader Redis -- so this returned False on every
	call in production and the `props_now_available` regen it gates has
	**never once fired**, on any slate, since it was written.

	That is why three prior incidents named in
	`_mlb_props_now_available_needs_regen`'s docstring (2026-08-01, 08-02,
	08-04) each got a logic fix that changed nothing: all of them sat
	downstream of this read. Measured again 2026-08-13 -- top-props written
	00:24:21 CDT with zero candidates, prop odds on disk from 10:08 CDT
	(18 pitcher / 171 hitter markets), artifact still empty at 11:43, while
	`daily_update.py` on the SAME box read those same files fine because it
	uses ordinary file IO.

	The keyvalue read is kept as a fallback rather than dropped: it can only
	turn a False into a True here, never the reverse, so nothing that works
	today can regress. Returning True is the side that causes work (one
	scoped regen, rate-limited by the caller's own cooldown); returning False
	is the side that causes the silent all-day stall being fixed.
	"""
	disk_count = 0
	try:
		disk_count = _oddsapi_snapshot_entry_count(
			json.loads(path.read_text(encoding="utf-8-sig")), key
		)
	except FileNotFoundError:
		disk_count = 0
	except Exception:
		disk_count = 0
	if disk_count > 0:
		return True
	state_count = _oddsapi_snapshot_entry_count(read_json_file(path), key)
	if state_count > 0:
		# Worth knowing about: it would mean these snapshots have started
		# being written through the state store after all, and the disk read
		# above is no longer the authoritative one.
		print(
			f"[live_refresh_loop] MLB_PROPS_SNAPSHOT_KEYVALUE_ONLY key={key} "
			f"path={path} entries={state_count}",
			flush=True,
		)
		return True
	return False


def _mlb_props_now_available_needs_regen(*, now_epoch: float, date_str: str) -> bool:
	"""daily_top_props_<date>.json is written once (or a few times) a day, as
	a side effect of the same daily-sim job this whole decision function
	gates -- it is the sole pregame source for every MLB prop candidate (see
	the comment on _mlb_live_lens_prop_candidates_from_artifact in
	syndicate/features/intelligence.py). The fingerprint diff above only
	reacts to roster/lineup changes, so a run that landed BEFORE OddsAPI
	posted today's player-prop lines (e.g. the previous evening's
	pre-generation for tomorrow's slate) produces a genuinely empty artifact
	and then has no reason to ever rerun -- lineups don't change just because
	a sportsbook posted a line. Confirmed live 2026-08-01: daily_top_props
	was generated 18:10 CT the prior evening with zero rows in every
	pitcher/hitter section, while real pitcher-prop odds sat on disk from
	08:37 CT that morning, untouched, for hours, because nothing else was
	watching for "odds landed after the empty write" as a trigger.

	The artifact being entirely ABSENT (not merely empty) needs the same
	trigger, not an exemption from it. The original "no artifact at all yet"
	early-return assumed that shape only happens pre-first-run, already
	covered by first_appearance/coldstart above. That assumption breaks the
	moment a run is killed mid-pipeline -- e.g. SYNDICATE_MLB_SIM_TIMEOUT_SECONDS
	firing on a scoped fingerprint_change resim -- because daily_update.py
	writes daily_summary_<date>.json early and the top-props artifact late;
	a run that dies in between leaves daily_summary present (so first_appearance
	never fires again) and top_props simply missing, forever, since nothing
	else reacts to "the file was never written" the way it reacts to "the file
	says zero rows." Confirmed live 2026-08-02: a 9-game fingerprint_change
	resim launched 08:00:57Z, timed out at 2700s (return_code=124) before
	reaching the top-props stage, and every following tick kept recording
	"no_change" because this function bailed out on the missing file instead
	of checking odds availability. Only skip the regen check when daily_summary
	is ALSO missing -- that is the genuine coldstart case first_appearance
	already owns.
	"""
	try:
		from syndicate.features.mlb.sources import daily_top_props_path
		from syndicate.features.mlb.sources import daily_snapshot_oddsapi_hitter_props_path
		from syndicate.features.mlb.sources import daily_snapshot_oddsapi_pitcher_props_path
		from syndicate.features.mlb.sources import load_json_or_gz_file
	except Exception:
		return False

	# DISK FIRST, THEN THE STATE STORE -- the same order, for the same reason, as
	# `_mlb_oddsapi_props_snapshot_has_entries` above. Lane
	# `mlb-sim-retrigger-churn`, 2026-09-18.
	#
	# This used `read_json_file` alone. On refresh-worker the state backend is
	# keyvalue and this path is not excluded from it, so that read went to REDIS
	# -- while the file is written to DISK by the vendored MLB app
	# (`flask_frontend._write_json_file`), and every other top-props reader
	# (`home.py`, `intelligence.py`, `mlb/hub.py`) reads disk. The predicate
	# therefore NEVER saw top props, fell through to "daily summary exists but top
	# props doesn't", and re-simmed the whole slate every time its cooldown
	# expired. Measured 2026-09-18: `MLB_PROPS_REGEN_DUE` six times 06:05-13:01Z,
	# all PREGAME, 19-37 min a run, while web served that day's top props from
	# disk with 12 real candidates. The regen was succeeding; only this check was
	# blind to it.
	top_props_path = daily_top_props_path(date_str)
	top_props = load_json_or_gz_file(top_props_path)
	if not isinstance(top_props, dict):
		top_props = read_json_file(top_props_path)
		if isinstance(top_props, dict) and _mlb_top_props_candidate_total(top_props) > 0:
			# Worth knowing about: it would mean top props started being written
			# through the state store, and the disk read is no longer the
			# authoritative one.
			print(
				f"[live_refresh_loop] MLB_TOP_PROPS_KEYVALUE_ONLY date={date_str} "
				f"candidates={_mlb_top_props_candidate_total(top_props)}",
				flush=True,
			)
	if isinstance(top_props, dict):
		candidates = _mlb_top_props_candidate_total(top_props)
		if candidates > 0:
			# The branch this fix makes reachable, named so production can show it
			# ran: before it, a day with real top props still read as "missing".
			print(
				f"[live_refresh_loop] MLB_PROPS_REGEN_SKIPPED date={date_str} "
				f"reason=top_props_present candidates={candidates}",
				flush=True,
			)
			return False
	elif not _mlb_daily_summary_path(date_str).exists():
		# Genuine coldstart -- first_appearance above already covers a slate
		# with no daily_summary yet, so there's nothing for this trigger to do.
		return False
	# else: daily_summary exists but top_props doesn't -- a prior run got far
	# enough to write daily_summary but was killed (or otherwise failed)
	# before reaching the top-props stage. Fall through and treat it the same
	# as "ran, but came back empty."

	has_pitcher_odds = _mlb_oddsapi_props_snapshot_has_entries(
		daily_snapshot_oddsapi_pitcher_props_path(date_str), "pitcher_props"
	)
	has_hitter_odds = _mlb_oddsapi_props_snapshot_has_entries(
		daily_snapshot_oddsapi_hitter_props_path(date_str), "hitter_props"
	)
	if not has_pitcher_odds and not has_hitter_odds:
		# Odds genuinely aren't posted yet -- the artifact being empty is
		# correct, not stale. Nothing to regenerate against.
		#
		# Logged because this branch is where `#419` hid: it was reached on
		# every call for months and said nothing, so "the guard declined" and
		# "the guard was never evaluated" were indistinguishable in the logs.
		print(
			f"[live_refresh_loop] MLB_PROPS_REGEN_SKIPPED date={date_str} reason=no_odds_on_disk",
			flush=True,
		)
		return False

	marker_path = _mlb_props_regen_marker_path()
	last = read_json_file(marker_path)
	last_epoch = float((last or {}).get("epoch") or 0.0) if isinstance(last, dict) else 0.0
	last_date = str((last or {}).get("date") or "") if isinstance(last, dict) else ""
	if last_epoch > 0.0 and last_date == date_str and (now_epoch - last_epoch) < _mlb_props_regen_cooldown_seconds():
		print(
			f"[live_refresh_loop] MLB_PROPS_REGEN_SKIPPED date={date_str} reason=cooldown "
			f"age_s={int(now_epoch - last_epoch)} cooldown_s={_mlb_props_regen_cooldown_seconds()}",
			flush=True,
		)
		return False

	# NB: deliberately no marker write here. This function is a pure
	# predicate; the cooldown is consumed by _record_mlb_props_regen_attempt()
	# on the launch path only. Writing it here spent the hour on the DECISION
	# rather than on a launch, so a decision that was then dropped downstream
	# (JOB_CAP_THROTTLED, or the caller preferring another trigger) silenced
	# the guard for an hour having done nothing at all.
	print(
		f"[live_refresh_loop] MLB_PROPS_REGEN_DUE date={date_str} "
		f"pitcher_odds={has_pitcher_odds} hitter_odds={has_hitter_odds}",
		flush=True,
	)
	return True


def _record_mlb_props_regen_attempt(*, now_epoch: float, date_str: str) -> None:
	"""Consume the props-regen cooldown. Call ONLY once a launch is committed.

	Split out of `_mlb_props_now_available_needs_regen` so the cooldown is
	spent on work actually being launched rather than on the predicate being
	consulted -- see the note at that function's return.
	"""
	write_json_file(
		_mlb_props_regen_marker_path(),
		{"epoch": now_epoch, "date": date_str, "reason": "props_now_available"},
	)


def _mlb_fingerprint_launch_path() -> Path:
	return _meta_dir() / "mlb_fingerprint_launch.json"


def _read_last_mlb_fingerprint_launch_epoch(date_str: str) -> float:
	"""When a fingerprint-triggered re-sim last launched for *date_str*, or 0.0.

	Its own file, NOT a field on last_mlb_sim_check.json, for the reason
	`_read_mlb_tip_off_simmed` gives: that record is rewritten on every check,
	and a field lost to an unrelated rewrite would silently turn the debounce
	off. Date-scoped, so a new day's first change launches at once.

	Fails OPEN (0.0, i.e. "no recent launch") on any read problem: the cost of
	that is exactly today's behaviour, one extra re-sim. The opposite failure --
	believing a launch happened when none did -- would hold a real change back
	for a whole gap with nothing to show for it.
	"""
	try:
		payload = read_json_file(_mlb_fingerprint_launch_path())
		if not isinstance(payload, dict) or str(payload.get("date") or "") != str(date_str):
			return 0.0
		return float(payload.get("epoch") or 0.0)
	except Exception:
		return 0.0


def _record_mlb_fingerprint_launch(*, now_epoch: float, date_str: str, game_pks: Any) -> None:
	"""Start the gap. Call ONLY once a fingerprint launch is committed. Never raises."""
	try:
		write_json_file(
			_mlb_fingerprint_launch_path(),
			{"epoch": now_epoch, "date": date_str, "game_pks": sorted(str(pk) for pk in (game_pks or []))},
		)
	except Exception as exc:
		print(f"[live_refresh_loop] MLB_FINGERPRINT_LAUNCH_MARK_FAILED date={date_str} {type(exc).__name__}: {exc}", flush=True)


def _intelligence_pipeline_busy() -> bool:
	# #55, sim side. The pipeline yielding to a resident sim is only half the
	# bound: at boot the pipeline starts FIRST and this gate fires ~5s later,
	# so the pipeline never sees a sim and both run. Confirmed in production
	# 2026-07-25 -- the worker OOM-looped with pipeline_defers=0.
	#
	# Imported lazily: pipeline.intelligence_state imports this module (also
	# lazily) for the mirror-image check, so a module-level import either way
	# would be a cycle.
	if not _env_bool("SYNDICATE_MLB_SIM_DEFER_TO_INTELLIGENCE", default=True):
		return False
	try:
		from pipeline.intelligence_state import intelligence_pipeline_busy

		return bool(intelligence_pipeline_busy())
	except Exception:
		# Never let this check be the reason a slate goes unsimmed.
		return False


def _max_consecutive_pipeline_defers() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_MAX_PIPELINE_DEFERS") or "").strip()
	try:
		value = int(raw or 5)
	except ValueError:
		value = 5
	return max(1, value)


def _max_pipeline_defer_seconds() -> int:
	"""Wall-clock companion to _max_consecutive_pipeline_defers.

	`#420`. The existing bound counts TICKS, and the docstring below claims it
	bounds the wait -- but a tick count is only a time bound if tick spacing is
	fixed, and it is not: the loop interval is configurable, ticks stretch
	under load, and a tick that returns early on another gate never reaches
	this counter at all. Measured 2026-08-13 on refresh-worker: 83 of 100 sim
	ticks in a 75-minute window returned `intelligence_pipeline_busy`, and only
	5 evaluations of the sim decision happened in that window -- which is the
	count-bound working exactly as designed, and still leaving the MLB slate's
	decision unevaluated for minutes at a stretch on a day when first pitch was
	12:06 CDT.

	Bounding on elapsed time as well makes the guarantee the docstring already
	claims: the decision cannot go unevaluated for longer than this, no matter
	what the tick cadence does. The headroom check below is unchanged and still
	has the final say, so this widens WHEN a breakthrough may be attempted, not
	whether it is safe to take.
	"""
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_MAX_PIPELINE_DEFER_SECONDS") or "").strip()
	try:
		value = int(raw or 600)
	except ValueError:
		value = 600
	return max(0, value)


def _last_pipeline_defer_state_path() -> Path:
	return _meta_dir() / "last_mlb_sim_pipeline_defer.json"


def _sim_pipeline_deferral_reason(*, now_epoch: float, date_str: str) -> str | None:
	"""Should the sim yield to the board build right now, or has it waited
	long enough that yielding has become starvation?

	The original #55 comment claimed this "costs at most one tick: the
	pipeline's run is finite". That was wrong in production and it is worth
	being precise about why, because the same mistake was made twice today in
	mirror image. An individual board build IS finite (~4 minutes, measured
	01:23:21 -> 01:27:23). Its DUTY CYCLE is not: it re-queues on a 60s
	interval, so it is busy far more often than it is idle. Finite-per-run
	does not imply finite-in-aggregate, and an unbounded wait on a
	near-continuous producer is equivalent to being switched off -- measured
	as 30 of 30 consecutive gate decisions returning intelligence_pipeline_busy
	with no sim launching at all.

	So the wait is bounded exactly as the board build's wait on the odds
	refresh is. Past the bound the question stops being "is the pipeline busy"
	and becomes the one that matters: is there memory for both. At 4GB there
	usually is -- sim ~1674MB plus board ~1479MB is ~3.2GB -- which is
	precisely the headroom the upgrade bought.

	Persisted rather than in-memory: this decision runs on the tick path and
	the counter has to survive across ticks, and across the restarts that
	deploys cause.
	"""
	if not _intelligence_pipeline_busy():
		if _read_pipeline_defer_count(date_str) > 0:
			_write_pipeline_defer_count(date_str, 0, now_epoch)
		return None

	defers = _read_pipeline_defer_count(date_str)
	stored_streak_start = _read_pipeline_defer_streak_start(date_str)
	streak_started = now_epoch if stored_streak_start is None else stored_streak_start
	waited_seconds = max(0.0, now_epoch - streak_started)
	max_wait = _max_pipeline_defer_seconds()
	# `#420`: either bound may end the wait. The count bound is the original
	# #55 behaviour; the elapsed bound makes it a real time guarantee when tick
	# spacing is not fixed (see _max_pipeline_defer_seconds).
	waited_long_enough = defers >= _max_consecutive_pipeline_defers() or (
		max_wait > 0 and waited_seconds >= max_wait
	)
	if not waited_long_enough:
		_write_pipeline_defer_count(date_str, defers + 1, now_epoch, since_epoch=streak_started)
		return "intelligence_pipeline_busy"

	headroom = _mlb_sim_memory_headroom_snapshot()
	if headroom is not None and headroom.get("sufficient"):
		print(
			f"[live_refresh_loop] SIM_PROCEEDING_DESPITE_BUSY_PIPELINE defers={defers} "
			f"waited_s={int(waited_seconds)} bound={'elapsed' if defers < _max_consecutive_pipeline_defers() else 'count'} "
			f"{json.dumps(headroom, sort_keys=True)}",
			flush=True,
		)
		_write_pipeline_defer_count(date_str, 0, now_epoch)
		return None
	# Genuinely no room. Keep deferring, but say so distinctly -- "waiting
	# politely" and "cannot fit" are different problems and should not share
	# one reason string.
	return "intelligence_pipeline_busy_and_no_headroom"


def _read_pipeline_defer_count(date_str: str) -> int:
	payload = read_json_file(_last_pipeline_defer_state_path())
	if not isinstance(payload, dict) or str(payload.get("date") or "") != date_str:
		return 0
	try:
		return max(0, int(payload.get("count") or 0))
	except (TypeError, ValueError):
		return 0


def _read_pipeline_defer_streak_start(date_str: str) -> float | None:
	"""Epoch at which the current unbroken defer streak began, None if no streak.

	`#420`. Separate reader rather than widening _read_pipeline_defer_count's
	return type, because existing tests patch that function by name and a
	tuple return would break them silently at the call site.

	Returns None rather than 0.0 for "absent" on purpose: epoch 0.0 is a
	legitimate value, and the caller selects with `is None`. Writing this as
	`streak_start or now_epoch` restarted the clock on every tick whenever the
	streak genuinely began at epoch 0 -- caught by
	test_elapsed_bound_ends_the_wait_even_below_the_count_bound, which is
	exactly the shape a unit test sees and production (large epochs) never
	would.
	"""
	payload = read_json_file(_last_pipeline_defer_state_path())
	if not isinstance(payload, dict) or str(payload.get("date") or "") != date_str:
		return None
	raw = payload.get("sinceEpoch")
	if raw is None:
		return None
	try:
		return max(0.0, float(raw))
	except (TypeError, ValueError):
		return None


def _write_pipeline_defer_count(
	date_str: str, count: int, now_epoch: float, *, since_epoch: float | None = None
) -> None:
	try:
		record: dict[str, Any] = {
			"date": date_str,
			"count": int(count),
			"epoch": float(now_epoch),
			"recordedAt": _utc_now(),
		}
		# Only carried while a streak is live; a reset (count=0) drops it so the
		# next streak starts its own clock rather than inheriting the last one's.
		if since_epoch is not None and int(count) > 0:
			record["sinceEpoch"] = float(since_epoch)
		write_json_file(_last_pipeline_defer_state_path(), record)
	except Exception:
		pass


def _mlb_daily_sim_decision(*, now_epoch: float, date_str: str) -> dict[str, Any]:
	if not _mlb_daily_sim_enabled():
		return {"force": False, "reason": "disabled"}
	pipeline_deferral = _sim_pipeline_deferral_reason(now_epoch=now_epoch, date_str=date_str)
	if pipeline_deferral is not None:
		return {"force": False, "reason": pipeline_deferral}
	if _mlb_daily_sim_process_still_running():
		# A previously launched sim subprocess is still alive. Every other
		# branch below (first_appearance, tip_off_window, fingerprint_change)
		# would just relaunch and immediately bounce off daily_update.py's own
		# run lock -- harmless, but on a slate with lineups posting throughout
		# pregame this fired on nearly every tick, each one spawning a doomed
		# subprocess purely to print "already holds the lock" and exit.
		return {"force": False, "reason": "previous_run_still_active"}
	try:
		if is_refresh_run_active():
			# Don't stack the sim's 1000-game Monte Carlo run + multi-profile
			# target generation on top of an in-flight odds refresh (which can
			# itself spawn WNBA SmartSim) -- confirmed OOM signature was two
			# independent heavy pipelines peaking concurrently in the same
			# container. One extra tick of delay here is cheap; a container
			# restart mid-sim is not.
			return {"force": False, "reason": "odds_refresh_active"}
	except Exception:
		pass
	# Memory gate: every branch below can return force=True and spawn the sim
	# subprocess, so check once here rather than at each return. A None
	# snapshot means headroom couldn't be measured (e.g. local dev without
	# cgroups) -- memory_headroom_snapshot's own contract says callers should
	# treat that as "not sufficient", but doing so here would make the sim
	# never run outside a container, so this only blocks on a measured
	# shortfall and leaves unmeasurable environments alone.
	headroom = _mlb_sim_memory_headroom_snapshot()
	if headroom is not None and not headroom.get("sufficient", True):
		print(f"[live_refresh_loop] MLB_DAILY_SIM_DEFERRED_LOW_MEMORY {json.dumps(headroom, sort_keys=True)}", flush=True)
		return {"force": False, "reason": "insufficient_memory_headroom", "memory": headroom}
	try:
		events = fetch_schedule_for_date("mlb", date_str)
	except Exception:
		events = []
	if not events:
		return {"force": False, "reason": "no_games_scheduled"}

	if not _mlb_daily_summary_path(date_str).exists():
		if _mlb_recent_sim_attempt_within_backoff(date_str):
			return {"force": False, "reason": "recent_attempt_backoff"}
		coldstart_batch = _next_mlb_sim_coldstart_batch(date_str, events)
		if coldstart_batch:
			return {"force": True, "reason": "first_appearance", "game_pks": coldstart_batch, "coldstart_batch": True}
		return {"force": True, "reason": "first_appearance"}

	window_minutes = _event_sim_force_window_minutes()
	if window_minutes > 0:
		starting_soon = events_starting_within(events, now_epoch=now_epoch, window_minutes=window_minutes)
		# ONCE PER GAME, not once per tick-while-in-window.
		#
		# This branch sits BEFORE the interval check below and returns early, so
		# it bypasses the 600s rate limiter entirely. It fires for any game
		# within the window and returns ALL of them, so on a staggered slate --
		# where something is nearly always within 30 minutes of first pitch --
		# the window is effectively always open and a game sitting in it was
		# resimmed on every launch opportunity until it started.
		#
		# MEASURED on production over 3 hours of a live slate (2026-08-07
		# 21:32-00:32Z): 10 launches, 8 of them tip_off_window, 49 game-sims
		# across 15 distinct games -- 3.3x per game, two games simmed 5x. The
		# only thing holding it lower was resource contention (239
		# intelligence_pipeline_busy + 49 previous_run_still_active deferrals),
		# so the effective resim rate was set by how busy the box was rather
		# than by any deliberate rule -- it would have risen on its own the
		# moment the worker got faster.
		#
		# The trigger exists to catch a LATE SCRATCH before first pitch. One
		# forced recheck per game does that; the other 3-4 are pure cost, paid
		# in the window where lineups are already settled.
		already = _read_mlb_tip_off_simmed(date_str)
		pending = sorted(
			{
				str(event.event_id).strip()
				for event in starting_soon
				if str(event.event_id or "").strip() and str(event.event_id).strip() not in already
			}
		)
		if pending:
			return {"force": True, "reason": "tip_off_window", "game_pks": pending}
		# Every game in the window has had its tip-off sim. Deliberately fall
		# THROUGH rather than returning -- the fingerprint/join-mismatch/
		# board-missing triggers below must still get their turn, which is
		# exactly what the old unconditional early return denied them for the
		# whole pregame window.

	last = _read_last_mlb_sim_check()
	last_epoch = float(last.get("epoch") or 0.0)
	last_date = str(last.get("date") or "")
	interval = _mlb_sim_check_interval_seconds()
	if last_epoch > 0.0 and last_date == date_str and (now_epoch - last_epoch) < interval:
		return {"force": False, "reason": "within_check_interval"}

	# Refresh the injury-report input right before computing fingerprints,
	# same cadence/placement as NBA/WNBA's _fetch_injuries call in
	# _should_force_sim_rerun above -- gated by the interval check just
	# passed, so this runs at most once per _mlb_sim_check_interval_seconds,
	# not every tick. Best-effort: a failed fetch just means this check
	# reacts to whatever injuries snapshot is already on disk (or none),
	# never blocks the sim decision itself.
	_fetch_mlb_injuries(date_str)
	# Same cadence and placement as the injuries fetch above, and for the same
	# reason one step further out: this is the ONLY writer of lineup data that
	# is not itself a sim run, so without it a posted lineup cannot move the
	# fingerprint that would cause it to be read.
	_fetch_mlb_lineup_state(date_str)
	current_fingerprints = _mlb_sim_input_fingerprint_by_game(date_str, events)
	stored_fingerprints = last.get("fingerprints") if last_date == date_str else None
	if not isinstance(stored_fingerprints, dict):
		# Covers three cases uniformly: no prior record at all, a prior record
		# for a different date, and a pre-migration record still holding the
		# old singular "fingerprint" string key (reading .get("fingerprints")
		# on that shape returns None for free). In all three we don't know
		# WHICH game(s) changed, so conservatively resim the whole slate this
		# one time -- the next check onward stores the new per-game shape and
		# scoping applies from then on.
		changed_game_pks = sorted(current_fingerprints.keys())
	else:
		changed_game_pks = sorted(game_pk for game_pk, current_hash in current_fingerprints.items() if stored_fingerprints.get(game_pk) != current_hash)

	# _mlb_join_mismatch_game_pks -> mlb_needs_resim_game_pks ->
	# build_mlb_market_board is a FULL market board build. Confirmed live
	# 2026-07-25: with the trigger enabled this ran on the worker's main loop
	# every sim tick, concurrently with the intelligence pipeline's own
	# _build_candidate_pool in its background thread, and OOM-killed the 2GB
	# container in ~14 seconds -- 355MB to dead, with the sim subprocess never
	# even launching. Two guards, cheapest first:
	#
	# 1. Short-circuit. If the fingerprint diff already found work, we are
	#    simming this tick regardless; the join-mismatch signal can only add
	#    games to a set we are already going to process. Deferring it to a
	#    later tick costs at most one interval of latency on a secondary
	#    trigger, and skips the expensive build entirely on exactly the ticks
	#    where the container is about to get busy.
	# 2. Memory gate. On a quiet slate (no fingerprint change) this still runs
	#    every tick, so gate the build itself on real headroom rather than
	#    only gating the sim launch further up -- that earlier gate measured
	#    ~1.7GB free and passed, because the blowup is here, after it.
	# NOTE: this is a PARTIAL mitigation, not the fix. Skipping the build when
	# headroom is already low helps only when the container is visibly close
	# to the limit; it cannot stop the failure actually observed, where the
	# build itself allocated from 355MB to past 2048MB in ~14 seconds -- any
	# pre-flight measurement passes comfortably right before that. The real
	# fix is to stop doing a full market board build on the main loop at all
	# (cache it, or derive the join-mismatch signal from an artifact the board
	# build already persists). Tracked in #23; deliberately not attempted here
	# because the obvious short-circuit (skip when changed_game_pks is already
	# non-empty) silently drops join-mismatch games from the merged set, which
	# test_mlb_daily_sim_decision_merges_fingerprint_and_join_mismatch_game_pks
	# exists to prevent.
	join_mismatch_game_pks = []
	join_headroom = _mlb_sim_memory_headroom_snapshot()
	if join_headroom is not None and not join_headroom.get("sufficient", True):
		print(
			f"[live_refresh_loop] MLB_JOIN_MISMATCH_CHECK_SKIPPED reason=insufficient_memory_headroom {json.dumps(join_headroom, sort_keys=True)}",
			flush=True,
		)
	else:
		join_mismatch_game_pks = _mlb_join_mismatch_game_pks(date_str)

	# A JSON read + the same board-building function cards.py already calls --
	# no market-board rebuild, so unlike join_mismatch above this is cheap
	# enough to run every tick regardless of what the other triggers found.
	# Deliberately NOT short-circuited by changed_game_pks: a game missing
	# from the board can have an already-recorded, unchanged fingerprint (see
	# _mlb_board_missing_game_pks docstring) and would otherwise never be
	# rescued.
	board_missing_game_pks = _mlb_board_missing_game_pks(date_str, set(current_fingerprints.keys()))

	# Cheapest trigger last -- a few small JSON reads, no market-board build.
	# Deliberately NOT short-circuited by the triggers above, for the same
	# reason board_missing_game_pks isn't (see its comment): the old
	# `if not changed_game_pks and ...` guard reasoned "no point paying even
	# that when we're launching anyway", but a scoped fingerprint_change
	# launch resims only the changed games and never reaches the top-props
	# stage -- so launching "anyway" does not regenerate props. That made the
	# guard self-sustaining: any slate with ongoing lineup/odds churn kept
	# changed_game_pks non-empty, which suppressed this check, which left
	# top_props empty, on every tick.
	#
	# Confirmed live 2026-08-04: 15 sims on disk and a clean exit_code 0, but
	# daily_top_props_2026-08-04.json held zero rows for 11+ hours while the
	# board served MLB moneylines only (4 candidates, no props at all). The
	# fix for the MISSING-artifact case shipped 2026-08-02 was correct and
	# still never ran, because this guard skipped it all day.
	#
	# When it does fire, its game_pks are merged below, which widens a scoped
	# launch to the full slate -- exactly what regenerating top-props needs.
	props_regen_game_pks: list[str] = []
	if _mlb_props_now_available_needs_regen(now_epoch=now_epoch, date_str=date_str):
		props_regen_game_pks = sorted(current_fingerprints.keys())

	# FINGERPRINT DEBOUNCE (lane `mlb-sim-retrigger-churn`, user decision
	# 2026-09-17). See `_mlb_sim_fingerprint_min_gap_seconds` for the
	# measurement. Applies ONLY when fingerprint change is the whole reason to
	# launch: join-mismatch, board-missing and props-regen repair a board that is
	# visibly wrong, so any of them launches at once and takes the changed games
	# along with it.
	#
	# THE ONE THING THIS MUST NOT DO IS ABSORB THE CHANGE. Recording the CURRENT
	# fingerprints here would mark these games as seen, and they would never
	# re-sim at all. Recording nothing is wrong the other way: `last_epoch` would
	# stay at the launch, the interval gate above would pass on every tick, and
	# every tick would repeat the injury fetch, the lineup fetch and the
	# join-mismatch market-board build -- the build this file already records as
	# having OOM-killed a worker. So record the CHECK (the interval keeps pacing
	# it) with the OLD stored fingerprints: the changed games stay changed,
	# later changes accumulate beside them, and all of them launch together when
	# the gap expires.
	if changed_game_pks and not (join_mismatch_game_pks or board_missing_game_pks or props_regen_game_pks):
		gap = _mlb_sim_fingerprint_min_gap_seconds()
		last_launch = _read_last_mlb_fingerprint_launch_epoch(date_str)
		if gap > 0 and last_launch > 0.0 and (now_epoch - last_launch) < gap:
			kept = stored_fingerprints if isinstance(stored_fingerprints, dict) else {}
			_record_mlb_sim_check(now_epoch, date_str, kept, launched=False)
			next_in_s = int(gap - (now_epoch - last_launch))
			print(
				f"[live_refresh_loop] MLB_SIM_FINGERPRINT_DEBOUNCED date={date_str} "
				f"changed_games={len(changed_game_pks)} game_pks={','.join(changed_game_pks)} "
				f"since_last_launch_s={int(now_epoch - last_launch)} gap_s={gap} next_in_s={next_in_s}",
				flush=True,
			)
			return {
				"force": False,
				"reason": "fingerprint_debounced",
				"changed_game_pks": changed_game_pks,
				"next_in_s": next_in_s,
			}

	if changed_game_pks or join_mismatch_game_pks or board_missing_game_pks or props_regen_game_pks:
		if changed_game_pks:
			# Starts the gap even when another trigger rode along: these games
			# are being re-simmed now either way. Also the first time production
			# can say WHICH games a fingerprint change was about -- before this,
			# `changed_game_pks` was computed and never printed.
			_record_mlb_fingerprint_launch(now_epoch=now_epoch, date_str=date_str, game_pks=changed_game_pks)
			print(
				f"[live_refresh_loop] MLB_SIM_FINGERPRINT_LAUNCH date={date_str} "
				f"changed_games={len(changed_game_pks)} game_pks={','.join(changed_game_pks)}",
				flush=True,
			)
		_record_mlb_sim_check(now_epoch, date_str, current_fingerprints, launched=True)
		merged_game_pks = sorted(
			set(changed_game_pks) | set(join_mismatch_game_pks) | set(board_missing_game_pks) | set(props_regen_game_pks)
		)
		if changed_game_pks:
			reason = "fingerprint_change"
		elif join_mismatch_game_pks:
			reason = "join_mismatch_needs_resim"
		elif board_missing_game_pks:
			reason = "board_missing_games"
		else:
			reason = "props_now_available"
		result: dict[str, Any] = {"force": True, "reason": reason, "game_pks": merged_game_pks}
		if join_mismatch_game_pks:
			result["join_mismatch_game_pks"] = join_mismatch_game_pks
		if board_missing_game_pks:
			result["board_missing_game_pks"] = board_missing_game_pks
		if props_regen_game_pks:
			result["props_regen_game_pks"] = props_regen_game_pks
			# Cooldown is consumed HERE, not in the predicate -- a launch is
			# committed at this point. Consumed even when `reason` ended up as
			# one of the other triggers: those widen to the full slate via
			# merged_game_pks above, and the top-props stage rebuilds the whole
			# artifact regardless of which games were resimmed, so the regen
			# this cooldown rate-limits genuinely does happen.
			_record_mlb_props_regen_attempt(now_epoch=now_epoch, date_str=date_str)
		return result

	_record_mlb_sim_check(now_epoch, date_str, current_fingerprints, launched=False)
	return {"force": False, "reason": "no_change"}


def _process_exists(pid: Any) -> bool:
	# Cross-platform PID-liveness probe, mirrored from
	# vendor/mlb_bettingv2/tools/daily_update.py's _acquire_daily_update_run_lock
	# guard (same proven fix applied there for live-odds-worker's stale-lock
	# crash loop earlier this session). Needed here because with
	# WEB_CONCURRENCY>1, the module-level _MLB_SIM_PROCESS handle below is
	# only visible to the gunicorn worker that launched it -- other workers
	# (and any worker after a container restart) have no in-memory signal at
	# all and must verify against the actual OS process table instead.
	# The OpenProcess/WaitForSingleObject probe that used to live here is now
	# the shared `process_liveness` helper every liveness site calls (#692).
	return pid_is_alive(pid, unknown=False)


def _process_cmdline(pid: Any) -> list[str] | None:
	return process_cmdline(pid)


def _process_matches_lock(pid: Any, expected_command: Any) -> bool:
	"""Guard against PID reuse: a dead sim's PID can be reassigned to an
	unrelated process within minutes on Render's low-PID-churn containers,
	which would make a stale pointer look perpetually "held" via
	_process_exists (a pure liveness probe, no identity check) alone.
	"""
	current = _process_cmdline(pid)
	if current is None:
		# Can't verify (no procfs and no psutil, process just exited) --
		# fall back to trusting the existing PID-liveness check alone.
		return True
	expected = expected_command if isinstance(expected_command, list) else []
	if not expected:
		return True
	return [str(part) for part in current] == [str(part) for part in expected]


# Hard ceiling on how long a "running" pointer is trusted regardless of PID
# checks. A real sim run (even a full slate at high sim counts) should
# finish well inside this; anything older is treated as an orphaned/stuck
# record so a fresh launch isn't blocked forever by a hang.
_MLB_SIM_MAX_RUNTIME_SECONDS = 90 * 60


def _mlb_sim_active_pointer_path() -> Path:
	return _mlb_sim_runs_state_dir() / "_active.json"


def _mlb_sim_last_attempt_marker_path() -> Path:
	# Deliberately separate from _mlb_sim_active_pointer_path -- see the
	# comment in _mlb_recent_sim_attempt_within_backoff for why the active
	# pointer can't be reused for this.
	return _mlb_sim_runs_state_dir() / "_last_attempt.json"


def _write_last_attempt_marker(meta: dict[str, Any]) -> None:
	try:
		write_json_file(_mlb_sim_last_attempt_marker_path(), meta)
	except Exception:
		pass


def _write_active_pointer(meta: dict[str, Any]) -> None:
	try:
		write_json_file(_mlb_sim_active_pointer_path(), meta)
	except Exception:
		pass


def _clear_active_pointer(expected_pid: Any = None) -> None:
	try:
		current = read_json_file(_mlb_sim_active_pointer_path())
		if isinstance(current, dict) and expected_pid is not None and int(current.get("pid") or 0) != int(expected_pid or 0):
			# Someone else's run is now the active pointer; don't clobber it.
			return
		write_json_file(_mlb_sim_active_pointer_path(), {})
	except Exception:
		pass


def _sim_run_duration_seconds(started_at: Any, finished_at: Any = None) -> int | None:
	"""`#388`. Duration as a FIELD, not something every reader re-derives.

	The two timestamps in a run record are not in the same zone -- the launcher
	stamps `started_at` in UTC (`_utc_now`) and `run_mlb_daily_sim_job.py`
	stamps its `finishedAt` in Central. Both parse correctly tz-aware, so the
	arithmetic is right and eyeballing the two strings is wrong. Emitting the
	number removes the trap.
	"""
	try:
		start_raw = str(started_at or "").strip()
		if not start_raw:
			return None
		start_dt = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
		if start_dt.tzinfo is None:
			start_dt = start_dt.replace(tzinfo=timezone.utc)
		end_raw = str(finished_at or "").strip()
		if end_raw:
			end_dt = datetime.fromisoformat(end_raw.replace("Z", "+00:00"))
			if end_dt.tzinfo is None:
				end_dt = end_dt.replace(tzinfo=timezone.utc)
		else:
			end_dt = datetime.now(timezone.utc)
		return max(0, int((end_dt - start_dt).total_seconds()))
	except Exception:
		return None


def _sim_run_already_finalized(record: Any) -> bool:
	"""Whether a stored run record already carries an outcome. `#388`.

	**Must tolerate BOTH schemas.** `run_mlb_daily_sim_job.py:394` writes
	camelCase (`ok`/`returnCode`/`startedAt`/`finishedAt`) and
	`_persist_finished_mlb_sim_run` writes snake_case (`state`/`exit_code`/
	`finished_at`). A wrapper-written record has **no `state` key at all**, so
	a check of `state != "running"` alone reads it as unfinalized and would
	overwrite a genuinely completed run with a death certificate.
	"""
	if not isinstance(record, dict):
		return False
	if record.get("finished_at") or record.get("finishedAt"):
		return True
	state = str(record.get("state") or "").strip().lower()
	return bool(state) and state != "running"


def _finalize_orphaned_sim_run(meta: dict[str, Any], *, state: str, detail: str) -> None:
	"""Write the death certificate for a run that ended without its launcher
	observing it. `#388`.

	**MEASURED 2026-08-12 on production:** 21 of 41 MLB runs that still had a
	status record sat at `state: "running"` forever -- one of them 40.7h old --
	while every run that DID finish read `exit_code: 0`. **There was not a
	single recorded failure, because the failure mode could not be recorded.**
	Correlated against the Render events API: a deploy during the run on 9/9
	orphans and 0/4 completions, with 25 deploys to refresh-worker in 17.8h.

	`_persist_finished_mlb_sim_run` is the only writer that can record an
	outcome and it reads the module-global `_MLB_SIM_RUN_META`, which the
	container restart that kills the sim also clears -- so the finalize can
	never run for exactly the runs that died.

	The active pointer is the durable half: it survives the restart the globals
	do not, and already carries date/run_stamp/pid/started_at. That makes the
	run's identity recoverable at precisely the moment `_shared_mlb_sim_still_running`
	decides the pointer is stale -- turning a silent clear into a recorded
	outcome, with no new state and no extra IO on the happy path.

	Consequence beyond bookkeeping: a killed run's artifact never lands, so the
	next tick re-derives `first_appearance`/`fingerprint_change` and relaunches.
	**A deploy is an unlogged re-sim trigger**, and it stays unlogged until
	these records say so.
	"""
	if not isinstance(meta, dict):
		return
	date_str = str(meta.get("date") or "").strip()
	run_stamp = str(meta.get("run_stamp") or "").strip()
	if not date_str or not run_stamp:
		return
	status_path = _mlb_sim_runs_state_dir() / f"{date_str}_{run_stamp}_status.json"
	try:
		existing = read_json_file(status_path)
	except Exception:
		existing = None
	if _sim_run_already_finalized(existing):
		return
	payload = dict(existing) if isinstance(existing, dict) and existing else dict(meta)
	payload.setdefault("date", date_str)
	payload.setdefault("run_stamp", run_stamp)
	started_at = payload.get("started_at") or payload.get("startedAt") or meta.get("started_at")
	payload["state"] = state
	payload["detail"] = detail
	payload["finished_at"] = _utc_now()
	payload["finalized_by"] = "orphan_reconcile"
	payload.setdefault("exit_code", None)
	duration_seconds = _sim_run_duration_seconds(started_at)
	if duration_seconds is not None:
		payload["duration_seconds"] = duration_seconds
	try:
		write_json_file(status_path, payload)
	except Exception:
		return
	# print, not logger.info -- logger.info never reaches Render's log collector.
	print(
		f"[live_refresh_loop] MLB_DAILY_SIM_ORPHANED date={date_str} run_stamp={run_stamp} "
		f"state={state} detail={detail} pid={meta.get('pid')} duration_seconds={duration_seconds}",
		flush=True,
	)


def _retire_stale_active_pointer(meta: dict[str, Any], *, state: str, detail: str) -> None:
	"""Record the outcome, THEN clear the pointer. `#388`.

	Order matters: clearing first loses the run identity the finalize needs.

	**ONLY THE SIM-TICK OWNER MAY WRITE A DEATH CERTIFICATE.** Measured in
	production 2026-08-12 20:34:43Z, within two minutes of `#388` going live:
	live-odds-worker stamped run 20260812_203340 `died_untracked` with
	"pid 110 no longer exists" while pid 110 was alive and working on
	refresh-worker, climbing 1014MB -> 2251MB. The active pointer is SHARED
	state (keyvalue, cross-service) but `_process_exists` is a LOCAL probe, so
	a non-owner asking 'is pid 110 here?' always gets no -- it is answering a
	different question than the one the pointer poses.

	`_mlb_sim_tick_owner_here` already encodes this and is already `false` on
	live-odds-worker; the defect was that the finalize did not consult it. Its
	own docstring says a non-owner should 'just observe' -- observing must not
	mean recording someone else's run as dead.

	The clear below is deliberately NOT gated: that is pre-existing behaviour
	for non-owners and narrowing it here would be a second, unmeasured change
	on top of an incident. This restores exactly the old semantics for
	non-owners while keeping the new record for the owner.
	"""
	# `#388`, second pass. Gating ONLY the write left the real record
	# unrecordable. MEASURED 2026-08-12: run 20260812_220813 was killed by a
	# refresh-worker restart at 22:19Z and still reads `state: running`, with no
	# orphan line on either service. live-odds-worker (SIM_TICK_OWNER=false) had
	# already CLEARED the shared pointer -- it can never see the owner's pid --
	# so when the owner rebooted there was nothing left to reconcile from.
	#
	# The first pass deliberately left the clear ungated to avoid a second
	# unmeasured change during an incident. That was the right call then and is
	# the wrong state to stay in: a non-owner must OBSERVE, not mutate. Its own
	# docstring already says so.
	#
	# Safe because the owner is the only service that launches MLB sims, and it
	# still clears through this same path -- so a stale pointer cannot wedge the
	# only thing the pointer gates. A non-owner still returns False and proceeds
	# exactly as before; the only change is that it no longer writes.
	if not _mlb_sim_tick_owner_here():
		return
	_finalize_orphaned_sim_run(meta, state=state, detail=detail)
	_clear_active_pointer(expected_pid=meta.get("pid"))


def _shared_mlb_sim_still_running() -> bool:
	"""Cross-worker, restart-safe check: is there a genuinely live sim
	process behind the shared active-run pointer? Falls back to False (safe
	to launch) on any ambiguity -- daily_update.py's own run-lock is the
	backstop against a genuine double-launch race, so a false negative here
	just costs a doomed extra subprocess, not a correctness problem; a false
	positive would silently block every future sim run.
	"""
	try:
		meta = read_json_file(_mlb_sim_active_pointer_path())
	except Exception:
		return False
	if not isinstance(meta, dict) or not meta:
		return False
	pid = meta.get("pid")
	started_at = str(meta.get("started_at") or "")
	try:
		started_dt = datetime.fromisoformat(started_at.replace("Z", "+00:00")) if started_at else None
	except Exception:
		started_dt = None
	if started_dt is not None:
		age_seconds = (datetime.now(timezone.utc) - started_dt).total_seconds()
		if age_seconds > _MLB_SIM_MAX_RUNTIME_SECONDS:
			# `#388`: each of these five branches is a decision that a run is
			# over. Recording WHICH one fired is the whole point -- an
			# undifferentiated "not running" is what made 51% of runs
			# indistinguishable from runs that never ended.
			_retire_stale_active_pointer(
				meta,
				state="killed_runtime_ceiling",
				detail=f"age_seconds={int(age_seconds)} exceeded _MLB_SIM_MAX_RUNTIME_SECONDS={_MLB_SIM_MAX_RUNTIME_SECONDS}",
			)
			return False
		# Same reasoning as the runtime ceiling above, but reacting to the run
		# having stopped ADVANCING rather than merely having lived a long
		# time -- the cross-container path is the one that wedged production
		# on 2026-08-04.
		if _mlb_sim_progress_is_stalled(meta):
			_retire_stale_active_pointer(
				meta,
				state="killed_stalled",
				detail="progress snapshot stopped advancing",
			)
			return False
		# A pointer recorded before this very process started can only belong
		# to a previous, now-dead container (single-instance service -- see
		# _PROCESS_STARTED_AT above) -- a definitive signal, unlike PID
		# liveness/cmdline matching, which can false-positive on a reused PID
		# whose /proc/<pid>/cmdline happens to be unreadable during the new
		# container's own early boot.
		if started_dt < _PROCESS_STARTED_AT:
			# `#388`: THE measured case -- 9/9 orphaned runs had a deploy
			# during the run, 0/4 completions did.
			_retire_stale_active_pointer(
				meta,
				state="killed_by_restart",
				detail=f"run started {started_at}, before this process started at {_PROCESS_STARTED_AT.isoformat()}",
			)
			return False
	if not _process_exists(pid):
		_retire_stale_active_pointer(
			meta,
			state="died_untracked",
			detail=f"pid {pid} no longer exists",
		)
		return False
	if not _process_matches_lock(pid, meta.get("command")):
		_retire_stale_active_pointer(
			meta,
			state="died_untracked",
			detail=f"pid {pid} cmdline no longer matches the launched command",
		)
		return False
	return True


_MLB_SIM_PROCESS: subprocess.Popen | None = None
_MLB_SIM_LOG_HANDLE: Any = None
_MLB_SIM_LOG_PATH: Path | None = None
_MLB_SIM_RUN_META: dict[str, Any] | None = None


def _mlb_sim_log_dir() -> Path:
	override = str(os.environ.get("SYNDICATE_MLB_SIM_LOG_DIR") or "").strip()
	path = Path(override) if override else Path(tempfile.gettempdir()) / "syndicate_mlb_sim_logs"
	path.mkdir(parents=True, exist_ok=True)
	return path


def _mlb_sim_runs_state_dir() -> Path:
	return reports_root() / "live_refresh_loop" / "mlb_sim_runs"


def _persist_finished_mlb_sim_run(*, state: str = "finished") -> None:
	# The worker's own stdout/stderr is the only place a sim subprocess's
	# traceback lives, and the web service has no way to see it directly (no
	# shared disk, no Render log API). _launch_mlb_daily_sim captures the
	# subprocess's output to a local file; this copies it into the shared
	# (Redis-backed) state store the moment we notice the process has exited,
	# so /api/ops/live-refresh/state?sim_date=&sim_run= can surface it remotely.
	global _MLB_SIM_LOG_HANDLE, _MLB_SIM_LOG_PATH, _MLB_SIM_RUN_META, _MLB_SIM_PROCESS
	meta = _MLB_SIM_RUN_META
	if meta is None:
		return
	try:
		if _MLB_SIM_LOG_HANDLE is not None:
			try:
				_MLB_SIM_LOG_HANDLE.close()
			except Exception:
				pass
		log_text = ""
		if _MLB_SIM_LOG_PATH is not None and _MLB_SIM_LOG_PATH.exists():
			try:
				log_text = _MLB_SIM_LOG_PATH.read_text(encoding="utf-8", errors="replace")
			except Exception:
				log_text = ""
		date_str = str(meta.get("date") or "")
		run_stamp = str(meta.get("run_stamp") or "")
		sim_base = _mlb_sim_runs_state_dir()
		if log_text:
			write_text_file(sim_base / f"{date_str}_{run_stamp}.log", log_text[-40000:])
		returncode = _MLB_SIM_PROCESS.returncode if _MLB_SIM_PROCESS is not None else None
		# `#388`: MERGE, don't replace. Two writers target this exact path with
		# different schemas -- run_mlb_daily_sim_job.py:394 writes camelCase
		# (ok/returnCode/timedOut/publishedArtifacts/sims/workers) and this one
		# writes snake_case. Last writer won and this one usually writes last:
		# MEASURED 2026-08-12, 40 of 41 records carried the launcher schema, so
		# the wrapper's own outcome fields -- publishedArtifacts and timedOut
		# among them -- were destroyed in 98% of runs. Reading first preserves
		# whatever the wrapper recorded before it exited.
		existing_status = None
		try:
			existing_status = read_json_file(sim_base / f"{date_str}_{run_stamp}_status.json")
		except Exception:
			existing_status = None
		status_payload = dict(existing_status) if isinstance(existing_status, dict) and existing_status else {}
		status_payload.update(meta)
		status_payload["state"] = state
		status_payload["exit_code"] = returncode
		status_payload["finished_at"] = _utc_now()
		duration_seconds = _sim_run_duration_seconds(
			status_payload.get("started_at") or status_payload.get("startedAt"),
		)
		if duration_seconds is not None:
			status_payload["duration_seconds"] = duration_seconds
		# `#388` third defect: the wrapper prints MLB_DAILY_SIM_START/_END with
		# flush=True, but _launch_mlb_daily_sim redirects its stdout to a file on
		# the worker disk -- so across 7 days of Render logs for both workers
		# there were 189 TRIGGERED lines and 0 START, 0 END, 0 TIMEOUT. Every sim
		# start was visible and no sim finish was. Emitting the completion from
		# the LAUNCHER (which already emits TRIGGERED and is not redirected)
		# closes the pair without fighting the redirect the log tail depends on.
		# Emitted BEFORE the write on purpose: the state-store write is the
		# half that can fail silently (it is what failed for every orphaned
		# run), so the log line has to be the one that survives it.
		print(
			f"[live_refresh_loop] MLB_DAILY_SIM_END date={date_str} run_stamp={run_stamp} "
			f"state={state} exit_code={returncode} duration_seconds={duration_seconds} "
			f"reason={meta.get('reason')} pid={meta.get('pid')}",
			flush=True,
		)
		write_json_file(sim_base / f"{date_str}_{run_stamp}_status.json", status_payload)
		_clear_active_pointer(expected_pid=meta.get("pid"))
	except Exception:
		pass
	finally:
		_MLB_SIM_LOG_HANDLE = None
		_MLB_SIM_LOG_PATH = None
		_MLB_SIM_RUN_META = None


def _mlb_sim_max_progress_stall_seconds() -> int:
	"""How long a sim may go without advancing before it is treated as hung.

	_MLB_SIM_MAX_RUNTIME_SECONDS (90 min) is a TOTAL-runtime ceiling, so a
	sim that dies early still holds the slot for the rest of the 90 minutes.
	Observed live 2026-08-04: pid 2517 wrote progress once at game 1 of 15,
	twenty seconds in, then never again -- and was still reported "running"
	93 minutes later. During that window no further sim could launch (the
	decision function skips while one is resident, which silently disables
	the props self-heal) and check_deploy_safety.py refused every deploy; a
	40-minute watcher waiting for a clear window never got one.

	A real run advances a game every ~3 minutes (15 games in 45-55 min), so
	the 15-minute default is ~5x the expected gap -- wide enough not to trip
	on a slow game or a coldstart batch, and 6x faster to notice than the
	runtime ceiling.
	"""
	raw_value = str(os.environ.get("SYNDICATE_MLB_SIM_MAX_PROGRESS_STALL_SECONDS") or "").strip()
	try:
		value = int(raw_value or 900)
	except ValueError:
		value = 900
	# Floor well above a single game's duration so this can never be tuned
	# into killing healthy runs.
	return max(300, value)


def _mlb_sim_progress_path(date_str: str, run_stamp: str) -> Path:
	# Mirrors scripts/run_mlb_daily_sim_job.py::_progress_path.
	return _mlb_sim_runs_state_dir() / f"{date_str}_{run_stamp}_progress.json"


def _mlb_sim_progress_is_stalled(meta: Any) -> bool:
	"""True when a run's progress file exists but has stopped advancing.

	Deliberately returns False when the progress file is absent or unparsable:
	a run that has not written its first snapshot yet (or a job version that
	does not emit one) must fall through to the runtime ceiling rather than
	be killed on missing evidence. Only a progress file that EXISTS and is
	old is treated as proof of a hang.
	"""
	if not isinstance(meta, dict):
		return False
	date_str = str(meta.get("date") or "").strip()
	run_stamp = str(meta.get("run_stamp") or "").strip()
	if not date_str or not run_stamp:
		return False
	try:
		progress = read_json_file(_mlb_sim_progress_path(date_str, run_stamp))
	except Exception:
		return False
	if not isinstance(progress, dict) or not progress:
		return False
	if bool(progress.get("done")):
		return False
	updated_at = str(progress.get("updated_at") or "").strip()
	if not updated_at:
		return False
	try:
		updated_dt = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
	except Exception:
		return False
	if updated_dt.tzinfo is None:
		# The job writes a local-time stamp; assume the worker's own zone.
		updated_dt = updated_dt.astimezone()
	stall_seconds = (datetime.now(timezone.utc) - updated_dt).total_seconds()
	if stall_seconds <= float(_mlb_sim_max_progress_stall_seconds()):
		return False
	print(
		f"[live_refresh_loop] MLB_SIM_PROGRESS_STALLED run_stamp={run_stamp} date={date_str} "
		f"stall_seconds={int(stall_seconds)} game_index={progress.get('game_index')} "
		f"game_total={progress.get('game_total')} threshold={_mlb_sim_max_progress_stall_seconds()}",
		flush=True,
	)
	return True


def _mlb_local_sim_run_is_stale() -> bool:
	# Mirrors the age check _shared_mlb_sim_still_running already applies to
	# the cross-container pointer -- confirmed missing here in production
	# 2026-07-24/25: a worker-launched sim that hangs without exiting keeps
	# .poll() returning None forever, so mlbDailySim reported
	# "previous_run_still_active" on every tick for 27+ minutes straight with
	# zero sim-job log output, permanently blocking that date's sim.
	meta = _MLB_SIM_RUN_META
	if not isinstance(meta, dict):
		return False
	started_at = str(meta.get("started_at") or "")
	try:
		started_dt = datetime.fromisoformat(started_at.replace("Z", "+00:00")) if started_at else None
	except Exception:
		started_dt = None
	if started_dt is None:
		return False
	age_seconds = (datetime.now(timezone.utc) - started_dt).total_seconds()
	if age_seconds > _MLB_SIM_MAX_RUNTIME_SECONDS:
		return True
	# Progress stall catches a hang far sooner than the total-runtime ceiling.
	return _mlb_sim_progress_is_stalled(meta)


def _kill_stale_mlb_sim_process() -> None:
	global _MLB_SIM_PROCESS
	process = _MLB_SIM_PROCESS
	meta = _MLB_SIM_RUN_META
	if process is not None:
		try:
			process.kill()
			process.wait(timeout=5)
		except Exception:
			pass
	if isinstance(meta, dict):
		print(
			f"[live_refresh_loop] MLB_DAILY_SIM_TIMEOUT date={meta.get('date')} pid={meta.get('pid')} "
			f"run_stamp={meta.get('run_stamp')} max_runtime_seconds={_MLB_SIM_MAX_RUNTIME_SECONDS}",
			flush=True,
		)
	_persist_finished_mlb_sim_run(state="timed_out")
	_MLB_SIM_PROCESS = None


def _mlb_daily_sim_process_still_running() -> bool:
	global _MLB_SIM_PROCESS
	if _MLB_SIM_PROCESS is not None:
		# Fast path: this worker holds the actual Popen handle for a sim it
		# launched itself, so its own .poll() is the most direct signal.
		try:
			still_running = _MLB_SIM_PROCESS.poll() is None
		except Exception:
			still_running = False
		if not still_running:
			_persist_finished_mlb_sim_run()
			_MLB_SIM_PROCESS = None
			return False
		# A live .poll() only proves the process hasn't exited -- it says
		# nothing about whether it's still making progress. Apply the same
		# _MLB_SIM_MAX_RUNTIME_SECONDS ceiling the shared-pointer fallback
		# below already enforces, so a hung subprocess this worker launched
		# itself can't block every future daily-sim tick forever.
		if _mlb_local_sim_run_is_stale():
			_kill_stale_mlb_sim_process()
			return False
		return True
	# No local handle -- either this worker never launched a sim, or a
	# container restart wiped the in-memory state. Either way, fall back to
	# the shared, PID-verified pointer so a sim launched by a different
	# gunicorn worker (or by this same worker before a restart) is still
	# correctly detected, instead of silently allowing a second sim to stack
	# on top of it.
	return _shared_mlb_sim_still_running()


def _launch_mlb_daily_sim(date_str: str, decision: dict[str, Any]) -> dict[str, Any]:
	global _MLB_SIM_PROCESS, _MLB_SIM_LOG_HANDLE, _MLB_SIM_LOG_PATH, _MLB_SIM_RUN_META
	run_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
	command = [
		sys.executable if (sys.executable and Path(sys.executable).exists()) else "python",
		str(REPO_ROOT / "scripts" / "run_mlb_daily_sim_job.py"),
		"--date", date_str,
		"--season", str(int(date_str[:4])),
		"--sims", str(_mlb_sim_count()),
		"--workers", str(_mlb_sim_workers()),
		"--reason", str(decision.get("reason") or ""),
	]
	game_pks = decision.get("game_pks")
	if isinstance(game_pks, (list, tuple, set)) and game_pks:
		# Present for tip_off_window/fingerprint_change/join_mismatch so only
		# the actually-impacted game(s) get resimmed, and (since 2026-07-25)
		# for first_appearance too, where _next_mlb_sim_coldstart_batch feeds
		# the slate through here a batch at a time instead of as one process
		# covering every game -- that unscoped run is what OOM-killed the 2GB
		# worker. Still absent for evening-next-day, and for first_appearance
		# on a slate small enough to fit in one batch.
		normalized_game_pks = sorted({str(game_pk).strip() for game_pk in game_pks if str(game_pk or "").strip()})
		if normalized_game_pks:
			command.extend(["--only-game-pks", ",".join(normalized_game_pks)])
	popen_kwargs: dict[str, Any] = {"cwd": str(REPO_ROOT)}
	if os.name == "nt":
		popen_kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
	else:
		popen_kwargs["start_new_session"] = True
	# The subprocess's merged stdout+stderr is captured to a binary-mode file
	# handle below, so whatever encoding the CHILD process's own stdout
	# defaults to (locale.getpreferredencoding, not UTF-8, when piped rather
	# than a console) is what lands on disk byte-for-byte. Any accented
	# player name printed there (progress line, traceback) then gets read
	# back with an enforced UTF-8 decode, which silently mangles it to the
	# replacement character -- confirmed as a real, reproducible bug, the
	# same symptom class as the still-open mojibake gap in player names
	# elsewhere on the board. Forcing the child's own stdout to UTF-8
	# removes the platform-dependent guess.
	popen_kwargs["env"] = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
	log_path = _mlb_sim_log_dir() / f"{date_str}_{run_stamp}.log"
	log_handle: Any = None
	try:
		log_handle = open(log_path, "wb")
		popen_kwargs["stdout"] = log_handle
		popen_kwargs["stderr"] = subprocess.STDOUT
	except Exception:
		log_handle = None
	try:
		process = subprocess.Popen(command, **popen_kwargs)
		_MLB_SIM_PROCESS = process
		_MLB_SIM_LOG_HANDLE = log_handle
		_MLB_SIM_LOG_PATH = log_path if log_handle is not None else None
		_MLB_SIM_RUN_META = {
			"date": date_str,
			"run_stamp": run_stamp,
			"pid": process.pid,
			"reason": decision.get("reason"),
			"command": command,
			"started_at": _utc_now(),
		}
		try:
			write_json_file(_mlb_sim_runs_state_dir() / f"{date_str}_{run_stamp}_status.json", {**_MLB_SIM_RUN_META, "state": "running"})
		except Exception:
			pass
		_write_active_pointer(dict(_MLB_SIM_RUN_META))
		_write_last_attempt_marker(dict(_MLB_SIM_RUN_META))
		# Recorded HERE, after Popen succeeded -- not at decision time. The
		# decision is computed on every tick and is frequently discarded
		# (measured: 239 intelligence_pipeline_busy + 49
		# previous_run_still_active deferrals in 3 hours), so marking a game
		# "tip-off simmed" when the decision was formed would retire the
		# late-scratch check for games that were never actually simmed.
		if str(decision.get("reason") or "") == "tip_off_window":
			_record_mlb_tip_off_simmed(date_str, decision.get("game_pks"))
		# `#390`: mirror MLB into the unified per-sport ledger. MLB keeps its own
		# richer record (mlb_sim_runs/, see `#388`) -- this is additive, so one
		# reader can answer the question for all sports instead of MLB needing a
		# different endpoint from everything else. Best-effort: a ledger write must
		# never be able to fail a sim launch.
		try:
			from syndicate.features.shared.sim_run_ledger import record_sim_run
			record_sim_run(
				sport="mlb",
				kind="daily_sim",
				date=date_str,
				run_stamp=run_stamp,
				started_at=_MLB_SIM_RUN_META.get("started_at") or _utc_now(),
				finished_at=None,
				state="running",
				trigger=str(decision.get("reason") or "") or None,
				scope=decision.get("game_pks"),
				service=str(service_marker("SYNDICATE_SERVICE_NAME") or "") or None,
				detail=f"pid={process.pid}",
			)
		except Exception:
			pass
		print(f"[live_refresh_loop] MLB_DAILY_SIM_TRIGGERED date={date_str} reason={decision.get('reason')} pid={process.pid} run_stamp={run_stamp}", flush=True)
		return {"ok": True, "pid": process.pid, "command": command, "reason": decision.get("reason"), "run_stamp": run_stamp}
	except Exception as exc:
		if log_handle is not None:
			try:
				log_handle.close()
			except Exception:
				pass
		return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "reason": decision.get("reason")}


# ---------------------------------------------------------------------------
# MLB Statcast player-feature refresh (whiff/barrel/xwOBA/pitch-mix -- #163).
# Weekly-cadence, not tick-cadence: the underlying scrape (pybaseball hitting
# Baseball Savant) is slow/heavy and network-bound, unlike the sim gate above.
# scripts/refresh_mlb_statcast_features.py's own is_stale() check means the
# per-tick cost the rest of the time is one cheap local file read -- this
# only actually launches a subprocess when the feature file is genuinely
# more than SYNDICATE_MLB_STATCAST_REFRESH_MAX_AGE_DAYS old (default 7).
# Originally wired into scripts/unified_daily_update.ps1, which turned out
# to never run in production at all (not referenced by render.yaml or any
# GHA workflow -- confirmed live 2026-07-30 the file stayed stuck on a
# 2026-05-12 generation date through two full deploys). Gated behind
# SYNDICATE_ENABLE_MLB_STATCAST_REFRESH_TRIGGER (default off), same
# dark-launch pattern as the daily-sim trigger above.
# ---------------------------------------------------------------------------

_MLB_STATCAST_REFRESH_PROCESS: subprocess.Popen | None = None
_MLB_STATCAST_REFRESH_MAX_RUNTIME_SECONDS = 90 * 60


def _mlb_statcast_refresh_enabled() -> bool:
	return _env_bool("SYNDICATE_ENABLE_MLB_STATCAST_REFRESH_TRIGGER", default=False)


def _mlb_statcast_refresh_check_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_STATCAST_REFRESH_CHECK_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 3600)
	except Exception:
		value = 3600
	return max(300, value)


def _mlb_statcast_refresh_max_age_days() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_STATCAST_REFRESH_MAX_AGE_DAYS") or "").strip()
	try:
		value = int(raw or 7)
	except Exception:
		value = 7
	return max(1, value)


def _mlb_statcast_refresh_status_path() -> Path:
	return _meta_dir() / "mlb_statcast_refresh_status.json"


def _mlb_statcast_refresh_process_still_running() -> bool:
	global _MLB_STATCAST_REFRESH_PROCESS
	if _MLB_STATCAST_REFRESH_PROCESS is not None:
		# Fast path: this worker holds the actual Popen handle for a refresh
		# it launched itself.
		try:
			still_running = _MLB_STATCAST_REFRESH_PROCESS.poll() is None
		except Exception:
			still_running = False
		if not still_running:
			return_code = _MLB_STATCAST_REFRESH_PROCESS.returncode
			try:
				write_json_file(_mlb_statcast_refresh_status_path(), {
					"state": "completed" if return_code == 0 else "error",
					"returnCode": return_code,
					"epoch": datetime.now(timezone.utc).timestamp(),
					"finishedAt": _utc_now(),
				})
			except Exception:
				pass
			_MLB_STATCAST_REFRESH_PROCESS = None
			return False
		return True
	# No local handle -- either this worker never launched one, or a
	# container restart wiped the in-memory state. Fall back to the
	# persisted status file, PID-verified, same shape as the MLB sim's
	# shared pointer (just without a separate cross-service "active" file --
	# this job is rare enough that the runtime ceiling below is sufficient).
	status = read_json_file(_mlb_statcast_refresh_status_path())
	if not isinstance(status, dict) or status.get("state") != "running":
		return False
	if not _process_exists(status.get("pid")):
		return False
	started_epoch = float(status.get("epoch") or 0.0)
	return started_epoch > 0.0 and (datetime.now(timezone.utc).timestamp() - started_epoch) <= _MLB_STATCAST_REFRESH_MAX_RUNTIME_SECONDS


def _mlb_statcast_refresh_decision(*, now_epoch: float) -> dict[str, Any]:
	if not _mlb_statcast_refresh_enabled():
		return {"launch": False, "reason": "disabled"}
	status = read_json_file(_mlb_statcast_refresh_status_path())
	last_epoch = float((status or {}).get("epoch") or 0.0)
	interval = _mlb_statcast_refresh_check_interval_seconds()
	if last_epoch > 0.0 and (now_epoch - last_epoch) < interval:
		return {"launch": False, "reason": "within_check_interval"}
	if _mlb_statcast_refresh_process_still_running():
		return {"launch": False, "reason": "already_running"}
	try:
		from scripts.refresh_mlb_statcast_features import is_stale
	except Exception as exc:
		return {"launch": False, "reason": f"import_failed:{type(exc).__name__}"}
	if not is_stale(_mlb_statcast_refresh_max_age_days()):
		return {"launch": False, "reason": "not_stale"}
	if _mlb_daily_sim_process_still_running():
		# Don't stack a slow external scrape on top of a resident sim
		# subprocess -- both draw from the same tight memory headroom.
		return {"launch": False, "reason": "sim_active"}
	headroom = _mlb_sim_memory_headroom_snapshot()
	if headroom is not None and not headroom.get("sufficient", True):
		return {"launch": False, "reason": "low_memory_headroom", "headroom": headroom}
	return {"launch": True, "reason": "stale"}


def _launch_mlb_statcast_refresh() -> dict[str, Any]:
	global _MLB_STATCAST_REFRESH_PROCESS
	command = [
		sys.executable if (sys.executable and Path(sys.executable).exists()) else "python",
		str(REPO_ROOT / "scripts" / "refresh_mlb_statcast_features.py"),
		"--max-age-days", str(_mlb_statcast_refresh_max_age_days()),
	]
	popen_kwargs: dict[str, Any] = {"cwd": str(REPO_ROOT)}
	if os.name == "nt":
		popen_kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
	else:
		popen_kwargs["start_new_session"] = True
	# Same platform-dependent-stdout-encoding bug as the MLB sim launch above
	# -- force the child's own stdout to UTF-8 so a binary-captured log can't
	# silently mangle an accented name into the replacement character.
	popen_kwargs["env"] = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
	log_path = _meta_dir() / "mlb_statcast_refresh.log"
	log_handle: Any = None
	try:
		log_handle = open(log_path, "wb")
		popen_kwargs["stdout"] = log_handle
		popen_kwargs["stderr"] = subprocess.STDOUT
	except Exception:
		log_handle = None
	status_path = _mlb_statcast_refresh_status_path()
	try:
		process = subprocess.Popen(command, **popen_kwargs)
		_MLB_STATCAST_REFRESH_PROCESS = process
		write_json_file(status_path, {
			"pid": process.pid,
			"command": command,
			"state": "running",
			"epoch": datetime.now(timezone.utc).timestamp(),
			"startedAt": _utc_now(),
		})
		print(f"[live_refresh_loop] MLB_STATCAST_REFRESH_TRIGGERED pid={process.pid}", flush=True)
		return {"ok": True, "launched": True, "pid": process.pid}
	except Exception as exc:
		if log_handle is not None:
			try:
				log_handle.close()
			except Exception:
				pass
		try:
			write_json_file(status_path, {"state": "error", "epoch": datetime.now(timezone.utc).timestamp(), "error": f"{type(exc).__name__}: {exc}"})
		except Exception:
			pass
		return {"ok": False, "launched": False, "error": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Evening next-day sim: with the GHA daily-update cron reduced to backup-only,
# nothing simmed tomorrow's slate until the date-rollover first_appearance
# gate fired after midnight Central -- fine for correctness, but it meant
# tomorrow's board never populated the evening before the way the old cron's
# --build-next-day step used to. This reuses the exact same sim launch path
# as the regular daily-sim gate (_launch_mlb_daily_sim / the shared
# _MLB_SIM_PROCESS tracking), just pointed at tomorrow's date and gated to a
# configurable evening window instead of firing all day.
# ---------------------------------------------------------------------------

def _mlb_evening_next_day_sim_enabled() -> bool:
	# Dark-launch default off, same posture as every other piece of the
	# worker-centric replacement for the GHA cron in this file.
	return _env_bool("SYNDICATE_MLB_EVENING_NEXT_DAY_SIM_ENABLED", default=False)


def _mlb_evening_next_day_sim_start_hour() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_EVENING_NEXT_DAY_SIM_START_HOUR") or "").strip()
	try:
		value = int(raw or 18)
	except Exception:
		value = 18
	return max(0, min(23, value))


def _mlb_evening_next_day_sim_decision(*, now_epoch: float, selected_date: str) -> dict[str, Any]:
	if not _mlb_evening_next_day_sim_enabled():
		return {"force": False, "reason": "disabled"}
	local_hour = central_datetime_from_epoch(now_epoch).hour
	if local_hour < _mlb_evening_next_day_sim_start_hour():
		return {"force": False, "reason": "before_evening_window"}
	if _mlb_daily_sim_process_still_running():
		# Covers both "today's sim is still running" and "we already launched
		# tomorrow's sim earlier this evening and it's still going" -- either
		# way, don't stack a second sim job on the same box.
		return {"force": False, "reason": "previous_run_still_active"}
	try:
		if is_refresh_run_active():
			return {"force": False, "reason": "odds_refresh_active"}
	except Exception:
		pass
	target_date = _look_ahead_target_date(selected_date)
	if _mlb_daily_summary_path(target_date).exists():
		return {"force": False, "reason": "already_simmed"}
	try:
		events = fetch_schedule_for_date("mlb", target_date)
	except Exception:
		events = []
	if not events:
		return {"force": False, "reason": "no_games_scheduled"}
	# Memory gate, checked last since real headroom is a moving target across
	# ticks. This replaces an old blanket "not any_live" gate: MLB games run
	# live most evenings roughly 1pm-midnight local, overlapping almost the
	# entire post-start-hour window, so that gate effectively never opened on
	# a normal game night -- unlike WNBA/soccer's next-day prep, which rides
	# the generic always-on look-ahead tick because their sim is cheap enough
	# to bundle into the ordinary odds-refresh step. Uses the exact same
	# snapshot helper and "unmeasurable is OK, only a measured shortfall
	# blocks" policy as _mlb_daily_sim_decision, which is the proof this is
	# safe: that decision gates TODAY's own sim launch purely on measured
	# headroom too, with no "not live" check at all, and already runs
	# alongside live games in production without incident.
	headroom = _mlb_sim_memory_headroom_snapshot()
	if headroom is not None and not headroom.get("sufficient", True):
		print(
			f"[live_refresh_loop] MLB_EVENING_NEXT_DAY_SIM_DEFERRED_LOW_MEMORY {json.dumps(headroom, sort_keys=True)}",
			flush=True,
		)
		return {"force": False, "reason": "insufficient_memory_headroom", "memory": headroom}
	return {"force": True, "reason": "evening_next_day_sim", "date": target_date}


# ---------------------------------------------------------------------------
# Look-ahead: proactively warm tomorrow's slate during idle ticks instead of
# only reacting once central_today_iso() rolls over to a new date. Reuses the
# same schedule_adapter helpers as the MLB tip-off-window check above (they
# already accept an arbitrary date_str), and the same single-active-refresh
# guard launch_refresh_run already enforces, so a look-ahead launch that
# collides with the day's own tick just skips gracefully like any other tick.
# ---------------------------------------------------------------------------

def _look_ahead_enabled() -> bool:
	# Defaults off, matching _mlb_daily_sim_enabled()'s dark-launch posture for
	# the same class of feature (replacing a piece of the GHA daily-update
	# cron): flip SYNDICATE_LOOK_AHEAD_ENABLED on once logs confirm it behaves
	# as expected.
	return _env_bool("SYNDICATE_LOOK_AHEAD_ENABLED", default=False)


def _look_ahead_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_LOOK_AHEAD_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 3600)
	except Exception:
		value = 3600
	return max(300, value)


def _last_look_ahead_check_path() -> Path:
	return _meta_dir() / "last_look_ahead_check.json"


def _read_last_look_ahead_check() -> tuple[dict[str, Any], bool]:
	# Returns (payload, read_ok). Must use read_json_file_result (not plain
	# read_json_file) so a transient keyvalue-backend read failure is
	# distinguishable from "never checked before" -- confirmed in production
	# 2026-07-24: the plain-read version let this interval gate get silently
	# defeated, producing 8 look-ahead relaunches for the same target date in
	# 5 hours (several only 6-30 minutes apart, well under the configured
	# 3600s interval), which stacked overlapping refresh_odds_sources.py runs
	# for that date and left it with zero completed sim/odds rows all day.
	# Mirrors _assert_refresh_manifest_read_ok's existing fail-closed pattern
	# for the same class of bug in the sibling concurrency guard.
	payload, ok = read_json_file_result(_last_look_ahead_check_path())
	return (payload if isinstance(payload, dict) else {}), ok


def _record_look_ahead_check(epoch: float, date_str: str, *, launched: bool) -> None:
	write_json_file(
		_last_look_ahead_check_path(),
		{"epoch": epoch, "date": date_str, "launched": bool(launched), "recordedAt": _utc_now()},
	)


def _look_ahead_target_date(selected_date: str) -> str:
	return (date.fromisoformat(selected_date) + timedelta(days=1)).isoformat()


def _look_ahead_has_scheduled_games(date_str: str, *, sports: str | None) -> bool:
	configured = [item.strip().lower() for item in (sports or "").split(",") if item.strip()] if sports else list(_LIVE_STATUS_CHECKERS.keys())
	for sport in configured:
		try:
			if fetch_schedule_for_date(sport, date_str):
				return True
		except Exception:
			continue
	return False


# LANE-AWARE LOOK-AHEAD (`#842`, lane `lookahead-day2-phase-lock`).
#
# Both look-ahead decisions stamp their marker BEFORE `_launch_look_ahead_refresh`
# runs, and the stamp stays when `launch_refresh_run` refuses the launch because
# this role's own refresh lane is busy. So a refused look-ahead waits a whole
# interval (3,600 s) for its next try. Measured on the fleet, refresh-worker logs
# 11-10 23:14 .. 11-18 12:55 CST: day 2 was refused `lane_busy` on 115 of 127
# attempts, and 114 of those 115 refusals were held by the SAME HOUR'S DAY-1
# look-ahead run (p50 165 s after its launch). Day 1 and day 2 both re-arm 3,600 s
# after their own stamps, so day 2's next try lands inside the next day-1 run
# again: a phase lock. Day 2 launched only while day-1 runs were shorter than
# that offset (7 of 18 on 11-11, runs ~390 s, offset ~500 s).
#
# With SYNDICATE_LOOK_AHEAD_LANE_WAIT on (absent = off = the old behaviour
# exactly):
# - a due look-ahead whose lane is busy WAITS: no stamp, no schedule fetch, no
#   launch attempt, no refusal line -- one read-only lane check per tick -- and
#   launches on the first tick the lane is free. Still at most ONE launch per
#   interval per day, because the stamp is written only when it launches.
# - a launch the mutex refuses `lane_busy` anyway (the check is read-only and can
#   race, or miss a queued external run) is rewound to retry in
#   _LOOK_AHEAD_LANE_RETRY_SECONDS, not a full interval. Any OTHER refusal
#   (state_unconfirmed, a launch error) keeps the full-interval stamp, so a lane
#   that cannot be read is never retried every tick.
# Day 1 is decided first in the tick, so when both are due and the lane frees,
# day 1 wins and day 2 takes the next free tick.
_LOOK_AHEAD_LANE_RETRY_SECONDS = 300


def _look_ahead_lane_wait_enabled() -> bool:
	return _env_bool("SYNDICATE_LOOK_AHEAD_LANE_WAIT", default=False)


def _look_ahead_lane_busy() -> bool:
	# Read-only (`is_refresh_run_active` mutates nothing), same default lane
	# `launch_refresh_run` would use for the look-ahead launch. A failed read
	# reads as free: the launch then meets the real mutex, and the rewind below
	# bounds what a wrong "free" can cost.
	try:
		return bool(is_refresh_run_active())
	except Exception:
		return False


def _look_ahead_rewind_after_lane_busy(
	result: dict[str, Any],
	decision: Mapping[str, Any],
	*,
	now_epoch: float,
	record: Any,
) -> None:
	"""Re-arm a look-ahead the lane mutex refused, so it retries in minutes, not an hour.

	No-op unless SYNDICATE_LOOK_AHEAD_LANE_WAIT is on and the launch was refused
	`lane_busy`. `record` is `_record_look_ahead_check` or its day-2 twin.
	"""
	if not _look_ahead_lane_wait_enabled():
		return
	if not isinstance(result, dict) or result.get("launched") or result.get("reasonCode") != "lane_busy":
		return
	target_date = str(decision.get("date") or "")
	if not target_date:
		return
	interval = _look_ahead_interval_seconds()
	retry = min(float(_LOOK_AHEAD_LANE_RETRY_SECONDS), float(interval))
	try:
		record(now_epoch - float(interval) + retry, target_date, launched=False)
	except Exception as exc:  # noqa: BLE001 - a failed rewind leaves the full-interval stamp, today's behaviour
		result["markerRewindError"] = f"{type(exc).__name__}: {exc}"
		return
	result["markerRewound"] = True
	result["retryInSeconds"] = int(retry)


def _look_ahead_decision(*, now_epoch: float, selected_date: str, any_live: bool | None) -> dict[str, Any]:
	if not _look_ahead_enabled():
		return {"launch": False, "reason": "disabled"}
	if any_live:
		# Never compete with a live tick for the container's resources.
		return {"launch": False, "reason": "sport_currently_live"}
	target_date = _look_ahead_target_date(selected_date)
	last, read_ok = _read_last_look_ahead_check()
	if not read_ok:
		# Fail closed: a keyvalue-store read failure must never be treated as
		# "never checked before" -- see _read_last_look_ahead_check's comment.
		return {"launch": False, "reason": "state_read_failed", "date": target_date}
	last_epoch = float(last.get("epoch") or 0.0)
	last_date = str(last.get("date") or "")
	interval = _look_ahead_interval_seconds()
	if last_epoch > 0.0 and last_date == target_date and (now_epoch - last_epoch) < interval:
		return {"launch": False, "reason": "within_check_interval", "date": target_date}
	if _look_ahead_lane_wait_enabled() and _look_ahead_lane_busy():
		# Due, but our lane is busy: wait without stamping (see the block above).
		return {"launch": False, "reason": "lane_busy_wait", "date": target_date}
	if not _look_ahead_has_scheduled_games(target_date, sports=_live_refresh_loop_sports()):
		_record_look_ahead_check(now_epoch, target_date, launched=False)
		return {"launch": False, "reason": "no_games_scheduled", "date": target_date}
	_record_look_ahead_check(now_epoch, target_date, launched=True)
	return {"launch": True, "reason": "warm_next_day_slate", "date": target_date}


# Second day of the look-ahead window (selected_date + 2), extending warm-up
# coverage to a full 48 hours as requested -- e.g. a WNBA slate starting
# tomorrow evening previously wasn't warmed until the day itself rolled
# over. Kept as fully separate functions/state file from the day-1 ones
# above (rather than adding a days_ahead parameter to them) so the existing
# day-1 tests' exact call-signature assertions can't be broken by this.

def _look_ahead_window_enabled() -> bool:
	return _env_bool("SYNDICATE_LOOK_AHEAD_48H_ENABLED", default=True)


def _look_ahead_target_date_day2(selected_date: str) -> str:
	return (date.fromisoformat(selected_date) + timedelta(days=2)).isoformat()


def _last_look_ahead_check_day2_path() -> Path:
	return _meta_dir() / "last_look_ahead_check_day2.json"


def _read_last_look_ahead_check_day2() -> tuple[dict[str, Any], bool]:
	# See _read_last_look_ahead_check's comment -- same fail-closed fix.
	payload, ok = read_json_file_result(_last_look_ahead_check_day2_path())
	return (payload if isinstance(payload, dict) else {}), ok


def _record_look_ahead_check_day2(epoch: float, date_str: str, *, launched: bool) -> None:
	write_json_file(
		_last_look_ahead_check_day2_path(),
		{"epoch": epoch, "date": date_str, "launched": bool(launched), "recordedAt": _utc_now()},
	)


def _look_ahead_decision_day2(*, now_epoch: float, selected_date: str, any_live: bool | None) -> dict[str, Any]:
	if not _look_ahead_enabled() or not _look_ahead_window_enabled():
		return {"launch": False, "reason": "disabled"}
	if any_live:
		return {"launch": False, "reason": "sport_currently_live"}
	target_date = _look_ahead_target_date_day2(selected_date)
	last, read_ok = _read_last_look_ahead_check_day2()
	if not read_ok:
		return {"launch": False, "reason": "state_read_failed", "date": target_date}
	last_epoch = float(last.get("epoch") or 0.0)
	last_date = str(last.get("date") or "")
	interval = _look_ahead_interval_seconds()
	if last_epoch > 0.0 and last_date == target_date and (now_epoch - last_epoch) < interval:
		return {"launch": False, "reason": "within_check_interval", "date": target_date}
	if _look_ahead_lane_wait_enabled() and _look_ahead_lane_busy():
		# Due, but our lane is busy (on the fleet: the same hour's day-1 run,
		# 114 of 115 measured refusals): wait without stamping.
		return {"launch": False, "reason": "lane_busy_wait", "date": target_date}
	if not _look_ahead_has_scheduled_games(target_date, sports=_live_refresh_loop_sports()):
		_record_look_ahead_check_day2(now_epoch, target_date, launched=False)
		return {"launch": False, "reason": "no_games_scheduled", "date": target_date}
	_record_look_ahead_check_day2(now_epoch, target_date, launched=True)
	return {"launch": True, "reason": "warm_day_after_next_slate", "date": target_date}


def _launch_look_ahead_refresh(decision: dict[str, Any]) -> dict[str, Any]:
	target_date = str(decision.get("date") or "")
	try:
		result = launch_refresh_run(
			date=target_date,
			sports=_live_refresh_loop_sports(),
			phase="pregame",
			regions=_live_refresh_loop_regions(),
			mode=_live_refresh_loop_mode(),
			execution_mode=_live_refresh_loop_execution_mode(),
			launch_mode=_live_refresh_loop_launch_mode(),
			skip_mirror=bool(_live_refresh_loop_skip_mirror()),
			mirror_only=False,
			dry_run=False,
			force_refresh=False,
		)
		print(f"[live_refresh_loop] LOOK_AHEAD_TRIGGERED date={target_date} reason={decision.get('reason')}", flush=True)
		return {"ok": True, "launched": True, "date": target_date, "result": result, "reason": decision.get("reason")}
	except ValueError as exc:
		# Same single-active-refresh guard the main tick already respects --
		# skip gracefully and retry next interval rather than erroring.
		# `reasonCode` (`#842`) tells a busy lane from an unreadable one; only
		# `lane_busy` is rewound by _look_ahead_rewind_after_lane_busy.
		return {
			"ok": False,
			"launched": False,
			"skipped": True,
			"date": target_date,
			"error": str(exc),
			"reasonCode": getattr(exc, "reason_code", None),
		}
	except Exception as exc:
		return {"ok": False, "launched": False, "date": target_date, "error": f"{type(exc).__name__}: {exc}"}


def _live_refresh_loop_phase() -> str:
	phase = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_PHASE") or "live").strip().lower()
	return phase if phase in {"live", "pregame", "all"} else "live"


def _live_refresh_loop_regions() -> str:
	return str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_REGIONS") or "us").strip() or "us"


def _live_refresh_loop_execution_mode() -> str:
	mode = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_EXECUTION_MODE") or "source").strip().lower()
	return mode if mode in {"source", "ingest"} else "source"


def _live_refresh_loop_mode() -> str:
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MODE") or os.environ.get("SYNDICATE_REFRESH_MODE") or "fast").strip().lower()
	return raw if raw in {"fast", "full"} else "fast"


def _live_refresh_loop_launch_mode() -> str:
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_LAUNCH_MODE") or "").strip().lower()
	if raw in {"detached_subprocess", "manifest_only", "external_runner"}:
		return raw
	fallback = str(os.environ.get("SYNDICATE_REFRESH_LAUNCH_MODE") or "").strip().lower()
	if fallback in {"detached_subprocess", "manifest_only", "external_runner"}:
		return fallback
	return "detached_subprocess"


def _live_refresh_loop_skip_mirror() -> bool:
	return _env_bool("SYNDICATE_LIVE_ODDS_REFRESH_SKIP_MIRROR", default=True)


def _live_refresh_loop_sports() -> str | None:
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_SPORTS") or "").strip()
	return raw or None


def _sweep_active_sports_strict() -> bool:
	"""Make `SYNDICATE_ACTIVE_SPORTS` absolute again, weekly carve-out included.

	The carve-out below is right for the configuration that exists today, but it
	takes an operator's "this service does not handle that sport" and overrides it
	on a predicate the operator did not write. That deserves an off switch, and
	the switch has to be here rather than "just remove the sport from the
	schedule", because a weekly sport's claim is derived from the schedule.

	Defaults OFF (carve-out active), because the failure it prevents is measured
	and the failure it could cause is hypothetical.
	"""
	return _env_bool("SYNDICATE_SWEEP_ACTIVE_SPORTS_STRICT", default=False)


def _sweep_ownership_exclusion(sport: str, *, date_str: str | None = None) -> str | None:
	"""Why THIS service must not sweep `sport`, or None to sweep it.

	WHY THIS EXISTS (2026-08-17). `_live_refresh_loop_effective_sports` fell back
	to "every season-active sport" whenever `SYNDICATE_LIVE_ODDS_REFRESH_SPORTS`
	was unset, which ignored BOTH `SYNDICATE_ACTIVE_SPORTS` and the per-sport
	ownership flags. Measured over 30h:

	    refresh-worker    swept mlb, nfl, soccer, wnba   (ACTIVE_SPORTS=nfl,
	                                                      MLB_REFRESH_TICK_OWNER=false)
	    live-odds-worker  swept NOTHING, for any sport   (ACTIVE_SPORTS=mlb,wnba,soccer,
	                                                      MLB_REFRESH_TICK_OWNER=true)

	Both services' behaviour was the exact inverse of their config. The
	ownership flags were set correctly -- `#129` had already fought this race
	once and written down that live-odds-worker is "the sole MLB odds-refresh
	owner again, not just nominally excluded from a race with another owner" --
	but the SWEEP path never consulted them, so refresh-worker swept everything,
	won the shared unnamespaced pregame cadence marker, and starved the
	designated owner permanently.

	EXCLUSION IS ONLY EVER ON EXPLICIT CONFIG. A service with no opinion keeps
	today's behaviour exactly:

	  * `SYNDICATE_ACTIVE_SPORTS` filters only when it is SET and non-empty.
	    Absent means "no opinion", not "nothing".
	  * `mlb` defers to `_mlb_refresh_tick_owner_here()`, which already defaults
	    TRUE when absent -- so only an explicit `false` excludes.

	WEEKLY SPORTS ARE DELIBERATELY NOT GATED HERE, and this was a correction:
	the first cut also applied `_weekly_sports_refresh_tick_owner_here()` and
	broke `test_run_tick_claims_weekly_sports_on_game_days`. Weekly ownership is
	DYNAMIC, not the static flag -- on a game day the fast tick CLAIMS
	nfl/ncaaf/ncaab even with the flag false, because refresh-worker's
	`_active_weekly_sports_for_date` drops them on the same predicate so exactly
	one owner still writes. Re-applying the raw flag here double-gates that and
	silently reintroduces the 24-hour NFL capture gap measured 2026-08-07.
	The existing test caught it; leaving weekly sports alone is the fix.

	This deliberately does NOT namespace the cadence marker. That would treat
	the symptom and leave an ungated sweep running on the wrong service; the
	ownership flags are the intended mutex and they are already correct.
	"""
	normalized = str(sport or "").strip().lower()
	if not normalized:
		return None
	raw_active = str(os.environ.get("SYNDICATE_ACTIVE_SPORTS") or "").strip()
	if raw_active:
		active = {piece.strip().lower() for piece in raw_active.split(",") if piece.strip()}
		if active and normalized not in active:
			# `#520`. THE WEEKLY CARVE-OUT ABOVE WAS HALF-APPLIED, and the half
			# that was missing is the half that had teeth.
			#
			# The docstring says weekly sports are deliberately not gated here,
			# because their ownership is DYNAMIC: on a game day the fast tick
			# CLAIMS nfl/ncaaf/ncaab and refresh-worker's
			# `_active_weekly_sports_for_date` drops exactly those, on the SAME
			# predicate, so one owner still writes. That reasoning was applied to
			# `WEEKLY_SPORTS_REFRESH_TICK_OWNER` and not to
			# `SYNDICATE_ACTIVE_SPORTS`, which sits above it and drops the sport
			# outright -- so the yield happened and the claim did not.
			#
			# Measured 2026-08-22 21:0x-21:14Z, with NFL games in progress:
			#
			#     live-odds-worker  SWEEP_OWNERSHIP_EXCLUDED kept=mlb,wnba,soccer
			#                       dropped=nfl:not_in_SYNDICATE_ACTIVE_SPORTS
			#     refresh-worker    SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP=false
			#     nfl book_grid     PUBLISH_SKIPPED_UNCHANGED, same checksum
			#                       155e7a2a5123 at 21:13:37Z and 21:14:48Z
			#     board age p50     36,478s (10.1h) against MLB's 487s
			#
			# This is the SAME 24-hour-stale-NFL symptom `#325`/2026-08-07
			# already fixed once at the launch site; it came back through a
			# different gate. `LIVE_MARKET_MAX_AGE_SECONDS` is 900s, so a price
			# that old is not merely stale -- every live NFL row is deleted by
			# `opportunity_gate` before it can reach the board.
			#
			# The write race stays impossible for the reason it was impossible
			# before: both sides call `_weekly_sport_claimed_by_fast_tick`. Do
			# not reimplement the predicate on either side.
			if (
				not _sweep_active_sports_strict()
				and normalized in _WEEKLY_SPORTS_TICK_EXCLUDABLE
				and _weekly_sport_claimed_by_fast_tick(normalized, str(date_str or central_today_iso()))
			):
				print(
					f"[live_refresh_loop] SWEEP_OWNERSHIP_WEEKLY_CLAIM sport={normalized} "
					f"kept=true reason=claimed_by_fast_tick_despite_SYNDICATE_ACTIVE_SPORTS",
					flush=True,
				)
			else:
				return "not_in_SYNDICATE_ACTIVE_SPORTS"
	if normalized == "mlb" and not _mlb_refresh_tick_owner_here():
		return "SYNDICATE_MLB_REFRESH_TICK_OWNER=false"
	return None


def _live_refresh_loop_effective_sports(selected_date: str) -> list[str]:
	# Mirrors launch_refresh_run's own sports resolution (configured override,
	# else season-active-for-date) so the WNBA-exclusion split below sees
	# exactly the same sport set the unscoped call would have covered.
	configured = _live_refresh_loop_sports()
	resolved = configured if configured else _active_sports_for_date(selected_date)
	candidates = [piece.strip().lower() for piece in resolved.split(",") if piece.strip()]

	kept: list[str] = []
	dropped: list[str] = []
	for sport in candidates:
		reason = _sweep_ownership_exclusion(sport, date_str=selected_date)
		if reason is None:
			kept.append(sport)
		else:
			dropped.append(f"{sport}:{reason}")
	if dropped:
		# NEVER DROP A SPORT SILENTLY. The failure this fixes was invisible for
		# weeks precisely because a sport that is skipped emits nothing, so the
		# only readable symptom was a sweep happening on the wrong service. An
		# empty `kept` is a legitimate answer (a service whose owned sports are
		# all out of season) and is allowed -- but it is never silent.
		print(
			f"[live_refresh_loop] SWEEP_OWNERSHIP_EXCLUDED date={selected_date} "
			f"kept={','.join(kept) or '<none>'} dropped={' '.join(dropped)}",
			flush=True,
		)
		# `#520`. NOT SILENT IS NOT THE SAME AS LEGIBLE. The line above ran every
		# tick for the whole of the NFL outage and named the right sport and the
		# right reason -- and read as routine partitioning, because a correct
		# exclusion and a catastrophic one are the same sentence.
		#
		# What separates them is whether the dropped sport is PLAYING. This is
		# the only remaining shape of the bug that the weekly carve-out above
		# does not fix: a NON-weekly sport (nba, nhl) excluded by
		# `SYNDICATE_ACTIVE_SPORTS` while in progress. That case is deliberately
		# NOT auto-claimed -- unlike the weekly sports there is no counterpart
		# that yields on the same predicate, so claiming it here would be a real
		# double-write race rather than a partition. So: say it, loudly, and let
		# a human move the ownership. A warning nobody can miss beats a race
		# nobody can see.
		try:
			for entry in dropped:
				sport_slug = entry.split(":", 1)[0]
				if _sport_has_in_progress_fixture(sport_slug, now_epoch=time.time()):
					print(
						f"[live_refresh_loop] SWEEP_OWNERSHIP_DROPPED_WHILE_LIVE "
						f"date={selected_date} sport={sport_slug} detail={entry} "
						f"-- this sport has a fixture in progress and this service will "
						f"not refresh its odds; confirm another owner does",
						flush=True,
					)
		except Exception as exc:  # noqa: BLE001 - a diagnostic must never break the tick
			print(
				f"[live_refresh_loop] SWEEP_OWNERSHIP_LIVENESS_PROBE_FAILED "
				f"error={type(exc).__name__}: {exc}",
				flush=True,
			)
	return kept


def _live_refresh_loop_sports_excluding_wnba(selected_date: str) -> str | None:
	# 2026-07-19 incident: the sim-vs-refresh mutex is a blanket gate over the
	# whole combined sports call, but the actual measured OOM risk (WNBA's
	# refresh leg spiking ~1.3-1.5GB RSS) is specific to WNBA. On a live MLB
	# slate with staggered tip-offs, an MLB sim can stay resident almost
	# continuously for hours, and gating everything on it starved MLB's own
	# (much cheaper) odds refresh for 3+ hours straight even though nothing
	# about refreshing MLB itself risks the OOM the mutex exists to prevent.
	# Used only when the mutex would otherwise block the whole tick -- the
	# normal (no sim contention) path still launches the full combined set
	# unchanged.
	sports = [sport for sport in _live_refresh_loop_effective_sports(selected_date) if sport != "wnba"]
	return ",".join(sports) if sports else None


def _status_payload() -> dict[str, Any]:
	status_path = _meta_dir() / "live_refresh_loop_status.json"
	latest_tick_path = _meta_dir() / "latest_live_refresh_tick.json"
	latest_status = read_json_file(status_path) or {}
	latest_tick = read_json_file(latest_tick_path) or {}
	return {
		"enabled": _is_live_refresh_loop_enabled(),
		"intervalSeconds": int(_live_refresh_loop_interval_seconds()),
		"phase": _live_refresh_loop_phase(),
		"regions": _live_refresh_loop_regions(),
		"executionMode": _live_refresh_loop_execution_mode(),
		"mode": _live_refresh_loop_mode(),
		"launchMode": _live_refresh_loop_launch_mode(),
		"skipMirror": bool(_live_refresh_loop_skip_mirror()),
		"sports": _live_refresh_loop_sports() or "active",
		"threadAlive": bool(_LIVE_REFRESH_LOOP_THREAD is not None and _LIVE_REFRESH_LOOP_THREAD.is_alive()),
		"latestStatus": latest_status,
		"latestTick": latest_tick,
	}


# Pregame relaunch cooldown: defense-in-depth against the retry-storm
# confirmed in production on 2026-07-16 -- the outer worker loop's fixed 60s
# sleep (now fixed separately, see run_live_odds_refresh_worker.py) let every
# tick relaunch the full predict-date + SmartSim pipeline before the previous
# cold-start attempt (20-30+ minutes) could finish, so a cold WNBA/MLB slate
# never completed. This cooldown applies independently of that fix and of
# _assert_no_active_refresh_run's own PID-based guard, so a pregame relaunch
# is blocked for a fixed window after the last attempt regardless of whether
# that guard correctly detects an in-flight detached subprocess.
def _pregame_relaunch_cooldown_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_PREGAME_RELAUNCH_COOLDOWN_SECONDS") or "").strip()
	try:
		value = int(raw or 1800)
	except Exception:
		value = 1800
	return max(0, value)


def _last_odds_refresh_launch_path() -> Path:
	return _meta_dir() / "last_odds_refresh_launch.json"


def _read_last_odds_refresh_launch() -> dict[str, Any]:
	payload = read_json_file(_last_odds_refresh_launch_path())
	return payload if isinstance(payload, dict) else {}


def _record_odds_refresh_launch(epoch: float) -> None:
	write_json_file(_last_odds_refresh_launch_path(), {"epoch": epoch, "recordedAt": _utc_now()})


def _odds_refresh_starvation_override_enabled() -> bool:
	# Off by default -- reverted 2026-07-18 after confirming in production
	# that "force through past N minutes" reintroduces the exact
	# stack-two-heavy-pipelines OOM the sim-mutex gate exists to prevent,
	# every time it fires, not just occasionally: WNBA's refresh leg alone
	# has been measured spiking to ~1.3-1.5GB RSS in this 2048MB container,
	# and a live MLB sim's process tree resident alongside it (~300-400MB)
	# plus worker/wrapper overhead (~400-450MB) leaves no safe headroom for
	# that spike at ANY ceiling length while a sim is genuinely still
	# running -- and sims chain back-to-back for hours on a live slate, so
	# "genuinely still running" is true almost continuously. A stale board
	# is the safer failure mode than an OOM crash-loop; this flag exists so
	# the override can be re-enabled deliberately once paired with an
	# actual memory-headroom check (or once WNBA's own spike is fixed)
	# rather than a blind timer.
	return _env_bool("SYNDICATE_LIVE_ODDS_REFRESH_STARVATION_OVERRIDE_ENABLED", default=False)


def _odds_refresh_starvation_ceiling_seconds() -> int:
	# The sim-vs-refresh mutual-exclusion gate (see the "MLB daily sim is still
	# running" check below) was added to stop two heavy pipelines stacking in
	# the same container. It didn't account for MLB sims relaunching
	# back-to-back on fingerprint changes (lineup/odds movement) throughout a
	# live slate -- confirmed in production 2026-07-18: sims chained for 90+
	# minutes straight, deferring every single odds-refresh tick in that
	# window, so WNBA/live odds/intelligence data went stale and the board
	# emptied out. This bounds the worst case: however long the sim mutex has
	# been blocking, force the refresh through after this many seconds of
	# staleness rather than deferring indefinitely -- a stale board is worse
	# than an occasional OOM-restart, which Render recovers from
	# automatically anyway.
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_STARVATION_CEILING_SECONDS") or "").strip()
	try:
		value = int(raw or 900)
	except Exception:
		value = 900
	return max(0, value)


def _odds_refresh_starved(*, now_epoch: float) -> bool:
	ceiling = _odds_refresh_starvation_ceiling_seconds()
	if ceiling <= 0:
		return True
	last = _read_last_odds_refresh_launch()
	last_epoch = float(last.get("epoch") or 0.0)
	if last_epoch <= 0.0:
		# No prior successful refresh recorded. This is the very first time
		# this check has ever run on this worker's data disk (the record file
		# is new), most commonly right at a cold worker start where the first
		# tick's "first_appearance"/"tip_off_window" sim launch and the
		# odds-refresh gate land in the same tick -- exactly the
		# stack-two-heavy-pipelines-at-once case the gate exists to prevent,
		# not the chained-relaunch staleness case the ceiling exists to
		# bound. So: not starved *yet* -- but seed the record with now_epoch
		# so the ceiling has a real anchor to count from. Production incident
		# 2026-07-18: without this seed, a worker that redeploys while sims
		# are ALREADY chaining back-to-back never got a first successful
		# refresh to record, so last_epoch stayed 0 forever and this branch
		# returned False on every single tick -- the ceiling could never
		# fire. Seeding here means "count from when we first started
		# watching," not "count from a success that may never happen."
		_record_odds_refresh_launch(now_epoch)
		return False
	return (now_epoch - last_epoch) >= ceiling


def _last_wnba_odds_refresh_launch_path() -> Path:
	return _meta_dir() / "last_wnba_odds_refresh_launch.json"


def _read_last_wnba_odds_refresh_launch() -> dict[str, Any]:
	payload = read_json_file(_last_wnba_odds_refresh_launch_path())
	return payload if isinstance(payload, dict) else {}


def _record_wnba_odds_refresh_launch(epoch: float) -> None:
	write_json_file(_last_wnba_odds_refresh_launch_path(), {"epoch": epoch, "recordedAt": _utc_now()})


def _wnba_odds_refresh_skip_seconds(*, now_epoch: float) -> float | None:
	# 2026-07-19: the "scope the sim-vs-refresh mutex to WNBA only" fix
	# (launch every other configured sport, defer only WNBA while a sim is
	# resident) fixed MLB's starvation by shifting the exact same risk onto
	# WNBA -- and the only escape hatch that existed at the time
	# (_odds_refresh_starved) tracks a GLOBAL last-launch timestamp that
	# keeps getting refreshed by the non-WNBA sports launching successfully,
	# so it could never detect "WNBA specifically has been skipped for
	# hours" even if enabled. This is a WNBA-specific equivalent. Returns
	# None if WNBA has never been recorded as launched (nothing to measure
	# a gap against yet) or launched too recently to matter.
	last = _read_last_wnba_odds_refresh_launch()
	last_epoch = float(last.get("epoch") or 0.0)
	if last_epoch <= 0.0:
		_record_wnba_odds_refresh_launch(now_epoch)
		return None
	return max(0.0, now_epoch - last_epoch)


def _wnba_odds_refresh_starvation_override_enabled() -> bool:
	# Off by default, deliberately: forcing WNBA's refresh through on a blind
	# timer while an MLB sim is resident is the exact mechanism
	# _odds_refresh_starvation_override_enabled() above already tried and
	# reverted for the whole-tick case, after confirming it reliably
	# reproduced the OOM it exists to prevent. Real production evidence from
	# 2026-07-19 (the same day the per-game MLB sim scoping and
	# memory-headroom checks landed) still measured only 900-1550MB of real
	# headroom on a busy 16-game slate -- under the 1800MB bar
	# _odds_refresh_memory_headroom_snapshot() requires -- so the
	# improvements help but don't make a blind timer safe on the busiest
	# days. This is a separate, explicit opt-in specifically for accepting
	# that residual risk in exchange for bounding how stale WNBA can get,
	# for whoever has visibility into current container memory to enable
	# deliberately (e.g. via Render's dashboard) rather than something this
	# code silently assumes is now safe.
	return _env_bool("SYNDICATE_WNBA_ODDS_REFRESH_STARVATION_OVERRIDE_ENABLED", default=False)


def _wnba_odds_refresh_starvation_ceiling_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_WNBA_ODDS_REFRESH_STARVATION_CEILING_SECONDS") or "").strip()
	try:
		value = int(raw or 2700)  # 45 minutes -- deliberately much longer than
		# the general 900s ceiling, since firing here means "force through
		# despite insufficient measured memory headroom," not just "despite
		# a resident sim."
	except Exception:
		value = 2700
	return max(0, value)


def _wnba_odds_refresh_starved(*, now_epoch: float) -> bool:
	if not _wnba_odds_refresh_starvation_override_enabled():
		return False
	skip_seconds = _wnba_odds_refresh_skip_seconds(now_epoch=now_epoch)
	if skip_seconds is None:
		return False
	return skip_seconds >= _wnba_odds_refresh_starvation_ceiling_seconds()


def _odds_refresh_memory_overlap_enabled() -> bool:
	return _env_bool("SYNDICATE_LIVE_ODDS_REFRESH_MEMORY_OVERLAP_ENABLED", default=True)


def _odds_refresh_min_headroom_bytes() -> int:
	# Default matches the worst WNBA-refresh-leg RSS spike measured in
	# production (~1528MB) plus a margin for the rest of the odds-refresh
	# process tree (~185MB) and slack -- i.e. this is deliberately set so the
	# gate only opens when there's real proof the WNBA-sized spike (the
	# thing that actually caused the 2026-07-18 OOM) would still fit,
	# not just "some headroom exists."
	raw = str(os.environ.get("SYNDICATE_LIVE_ODDS_REFRESH_MIN_HEADROOM_MB") or "").strip()
	try:
		value = int(raw or 1800)
	except Exception:
		value = 1800
	return max(0, value) * 1024 * 1024


def _soccer_resim_trigger_enabled() -> bool:
	# Default OFF, same posture SYNDICATE_ENABLE_MLB_DAILY_SIM_TRIGGER takes.
	# This puts a market-board build on the tick path, which is exactly the
	# shape of call that OOM-killed the 2GB refresh-worker on 2026-07-25 --
	# so it ships dark and gets turned on deliberately, per service.
	return _env_bool("SYNDICATE_ENABLE_SOCCER_RESIM_TRIGGER", default=False)


def _soccer_resim_tick_owner_here() -> bool:
	# Which service owns this decision. Mirrors _mlb_sim_tick_owner_here /
	# _mlb_refresh_tick_owner_here. Defaults true so a service with no
	# explicit opinion keeps whatever the enable flag says; set false on
	# refresh-worker so this lands on live-odds-worker instead -- refresh-
	# worker already carries the MLB sim AND the intelligence pipeline,
	# while live-odds-worker runs neither.
	raw = str(os.environ.get("SYNDICATE_SOCCER_RESIM_TICK_OWNER") or "").strip().lower()
	if not raw:
		return True
	return raw in ("1", "true", "yes", "y", "on")


def _soccer_resim_check_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_SOCCER_RESIM_CHECK_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 900)
	except Exception:
		value = 900
	return max(120, value)


def _last_soccer_resim_check_path() -> Path:
	return _meta_dir() / "last_soccer_resim_check.json"


def _soccer_join_mismatch_leagues(*, now_epoch: float, date_str: str) -> list[str]:
	"""Soccer leagues whose market board has at least one odds<->sim
	needs-resim mismatch, i.e. the book is quoting an entity SoccerSim did
	not project for that market.

	Returns [] for every "don't act" case (disabled, not this service's
	lane, inside the check interval, insufficient memory, or any error) --
	this runs on the main loop, so it must never be the reason a tick dies.
	"""
	if not _soccer_resim_trigger_enabled() or not _soccer_resim_tick_owner_here():
		return []
	last = read_json_file(_last_soccer_resim_check_path())
	last = last if isinstance(last, dict) else {}
	last_epoch = float(last.get("epoch") or 0.0)
	last_date = str(last.get("date") or "")
	if last_epoch > 0.0 and last_date == date_str and (now_epoch - last_epoch) < _soccer_resim_check_interval_seconds():
		return []

	# build_soccer_market_board is cached (60s TTL + artifact signature), but
	# a cold key still assembles a full board per league, so gate on real
	# measured headroom exactly as the MLB join-mismatch check does. None
	# means "couldn't measure" and is treated as insufficient.
	headroom = _mlb_sim_memory_headroom_snapshot()
	if headroom is None or not headroom.get("sufficient", False):
		print(
			f"[live_refresh_loop] SOCCER_JOIN_MISMATCH_CHECK_SKIPPED reason=insufficient_memory_headroom "
			f"{json.dumps(headroom, sort_keys=True) if headroom else '{}'}",
			flush=True,
		)
		return []

	try:
		from syndicate.features.soccer.market_board import soccer_needs_resim_event_ids
		from syndicate.features.soccer.sources import active_leagues_for_date

		leagues_with_mismatch: list[str] = []
		for league in active_leagues_for_date(date_str):
			try:
				if soccer_needs_resim_event_ids(league, date_str):
					leagues_with_mismatch.append(str(league))
			except Exception as exc:
				print(
					f"[live_refresh_loop] SOCCER_JOIN_MISMATCH_LEAGUE_ERROR league={league} "
					f"error={type(exc).__name__}: {exc}",
					flush=True,
				)
	except Exception as exc:
		print(f"[live_refresh_loop] SOCCER_JOIN_MISMATCH_CHECK_ERROR error={type(exc).__name__}: {exc}", flush=True)
		return []

	write_json_file(
		_last_soccer_resim_check_path(),
		{"epoch": now_epoch, "date": date_str, "leagues": sorted(leagues_with_mismatch), "recordedAt": _utc_now()},
	)
	return sorted(leagues_with_mismatch)


def _odds_refresh_memory_headroom_snapshot() -> dict[str, Any] | None:
	# Unlike the time-based starvation override above (reverted 2026-07-18
	# after it forced refreshes into an actually-resident sim and OOMed the
	# container regardless of how long it waited), this checks REAL,
	# currently-measured memory headroom rather than guessing from elapsed
	# time or trigger type. A "--only-game-pks"-scoped sim CAN have a much
	# smaller footprint than the old whole-slate sim -- but not always: a
	# profile with no same-day baseline yet silently falls back to
	# simulating everything (see docs/fix_notes_log.md / commit bc614d77),
	# so scope alone can't prove it's safe. Measuring the container's actual
	# cgroup headroom at decision time can. Returns None when headroom can't
	# be measured at all (e.g. local dev without cgroups) -- callers treat
	# that the same as "not sufficient," preserving the original safe
	# defer-while-sim-running behavior rather than guessing.
	if not _odds_refresh_memory_overlap_enabled():
		return None
	try:
		from syndicate.features.shared.memory_observability import memory_headroom_snapshot
	except Exception:
		return None
	return memory_headroom_snapshot(_odds_refresh_min_headroom_bytes())




def _last_pregame_launch_path() -> Path:
	return _meta_dir() / "last_pregame_refresh_launch.json"


def _read_last_pregame_launch() -> dict[str, Any]:
	payload = read_json_file(_last_pregame_launch_path())
	return payload if isinstance(payload, dict) else {}


def _record_pregame_launch(epoch: float, date_str: str, sports: Any = None) -> None:
	"""Stamp the cooldown. PER-SPORT since 2026-08-14; `epoch` kept for rollback.

	Only the sports actually in THIS launch are stamped -- a sport excluded by
	owner rules or by the cadence filter keeps its window armed, which is the
	same rule `_apply_pregame_sport_cadence`'s own comment states for markers.

	`epoch`/`date` are still written unchanged so that rolling this file back
	leaves a marker the OLD global reader understands. A new reader treats a
	sport with no entry of its own as inheriting `epoch`, so the first tick
	after this deploys does not stampede every sport at once.
	"""
	existing = _read_last_pregame_launch()
	carried = existing.get("sports") if isinstance(existing.get("sports"), dict) else {}
	per_sport: dict[str, float] = dict(carried) if str(existing.get("date") or "") == date_str else {}
	for sport in (sports or []):
		normalized = str(sport).strip().lower()
		if normalized:
			per_sport[normalized] = float(epoch)
	write_json_file(
		_last_pregame_launch_path(),
		{"epoch": epoch, "date": date_str, "sports": per_sport, "recordedAt": _utc_now()},
	)


def _off_hours_max_staleness_seconds() -> int:
	# How stale the odds may get while NO tracked game is live AND nothing
	# tracked has a game left today (see _off_hours_game_day_max_staleness_seconds
	# for the shorter ceiling used on an actual game day). 3600 bounds
	# worst-case staleness at one hour for a truly dead period -- the moment
	# any game goes live, full cadence resumes on the next tick regardless of
	# this. 0 disables the gate entirely.
	raw = str(os.environ.get("SYNDICATE_ODDS_OFF_HOURS_MAX_STALENESS_SECONDS") or "").strip()
	try:
		value = int(raw or 3600)
	except Exception:
		value = 3600
	return max(0, value)


def _off_hours_game_day_max_staleness_seconds() -> int:
	# #15 follow-up (2026-08-04): a flat 3600s ceiling applied even when a
	# tracked sport had a game still ahead of us today, which could reduce
	# an entire slate's pregame window to one or two real odds captures --
	# not enough resolution to see a real steam move (movement_velocity/
	# is_steam_move in odds_refresh_tracking.py need multiple captures to
	# mean anything) or to give price-CLV a meaningful pregame trajectory,
	# not just an open and a close. 900 restores roughly the cadence the
	# idle interval + pregame cooldown already gave before the off-hours
	# gate was added (see that gate's own comment at its call site) --
	# tighter than the fully-dead-period ceiling above, but nowhere near
	# live-phase's 60s. 0 disables this tier (falls back to the flat
	# ceiling above for every off-hours tick, matching pre-#15-follow-up
	# behavior).
	raw = str(os.environ.get("SYNDICATE_ODDS_OFF_HOURS_GAME_DAY_MAX_STALENESS_SECONDS") or "").strip()
	try:
		value = int(raw or 900)
	except Exception:
		value = 900
	return max(0, value)


def _off_hours_gate_blocks_launch(*, now_epoch: float, any_live: bool | None, date_str: str | None = None) -> bool:
	"""#15. True when nothing is live and a sweep ran recently enough.

	Only a definite any_live=False can block: None means adaptive is off or
	the liveness signal was unreadable, and a sweep that cannot establish
	liveness must run, not starve (same fail-open rule as the empty-board
	guard). A missing/unreadable launch marker also fails open -- the sweep
	that then runs writes the marker, so the gate self-heals.

	Ceiling is tiered, not flat: shorter while a tracked sport still has a
	game ahead of us today (_any_tracked_sport_has_upcoming_game), the
	original flat ceiling otherwise (nothing tracked has anything left to
	move a line on today).
	"""
	if any_live is not False:
		return False
	# A sport whose OWN pregame interval has elapsed is not blocked by another
	# sport's recent sweep. This ceiling is GLOBAL -- any launch resets it -- so
	# with the tick following per-sport due times, an NHL sweep 10 min ago would
	# otherwise hold a due NFL sweep for up to 15 min more. The storm bound is
	# kept by the per-sport markers: a sport counts as due at most once per its
	# own interval, and only under `_pregame_sports_due_in_seconds`' strict rules.
	if _pregame_tick_follows_due_enabled():
		try:
			due_now = sorted(
				sport for sport, due_in in _pregame_sports_due_in_seconds(now_epoch=now_epoch).items() if due_in <= 0
			)
		except Exception:
			due_now = []
		if due_now:
			print(
				f"[live_refresh_loop] OFF_HOURS_GATE_BYPASSED_SPORT_DUE sports={','.join(due_now)}",
				flush=True,
			)
			return False
	resolved_date = date_str or central_today_iso()
	game_day = _any_tracked_sport_has_upcoming_game(resolved_date, now_epoch=now_epoch)
	ceiling = _off_hours_game_day_max_staleness_seconds() if game_day else _off_hours_max_staleness_seconds()
	if ceiling <= 0:
		return False
	# Lane `slate-starting-soon-phase`: this ceiling is GLOBAL (any sport's launch
	# resets it), so at 900 s it could hold a T-10 closing sweep off for most of
	# its window. While any tracked sport starts soon, use the starting-soon
	# relaunch cooldown instead -- shorter, but still a storm bound.
	if _slate_phase.starting_soon_enabled():
		try:
			configured = _live_refresh_loop_sports()
			tracked = [item.strip().lower() for item in configured.split(",") if item.strip()] if configured else list(_LIVE_STATUS_CHECKERS.keys())
			if any(_slate_phase.current_phase(sport, now_epoch=now_epoch, date_str=resolved_date, need_live=False).phase == _slate_phase.PHASE_STARTING_SOON for sport in tracked):
				ceiling = min(ceiling, _slate_phase.starting_soon_relaunch_cooldown_seconds())
		except Exception:
			pass
	try:
		last = _read_last_odds_refresh_launch()
		last_epoch = float(last.get("epoch") or 0.0)
	except Exception:
		return False
	if last_epoch <= 0.0:
		return False
	return (now_epoch - last_epoch) < ceiling


def _weather_fetch_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_MLB_WEATHER_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 3600)
	except Exception:
		value = 3600
	return max(0, value)


def _maybe_launch_weather_fetch(*, now_epoch: float, date_str: str) -> dict[str, Any] | None:
	"""#84. At most one NWS park-weather fetch per interval (default hourly).

	Detached like the other subprocess jobs so a slow NWS response cannot
	stall the tick. Gated on MLB being an effective sport for the date; 0
	disables. Fail-open on marker problems means at worst an extra hourly
	fetch against a free, keyless API.
	"""
	interval = _weather_fetch_interval_seconds()
	if interval <= 0:
		return None
	try:
		if "mlb" not in _live_refresh_loop_effective_sports(date_str):
			return None
	except Exception:
		return None
	marker_path = _meta_dir() / "last_weather_fetch.json"
	try:
		payload = read_json_file(marker_path)
		last_epoch = float(payload.get("epoch") or 0.0) if isinstance(payload, dict) else 0.0
	except Exception:
		last_epoch = 0.0
	if last_epoch > 0.0 and (now_epoch - last_epoch) < interval:
		return None
	try:
		write_json_file(marker_path, {"epoch": now_epoch, "date": date_str})
	except Exception:
		pass
	log_path = _meta_dir() / "weather_fetch.log"
	try:
		with open(log_path, "ab") as log_handle:
			process = subprocess.Popen(
				[sys.executable, str(REPO_ROOT / "scripts" / "fetch_mlb_weather.py"), "--date", date_str],
				stdout=log_handle,
				stderr=subprocess.STDOUT,
				cwd=str(REPO_ROOT),
			)
		print(f"[live_refresh_loop] WEATHER_FETCH_LAUNCHED date={date_str} pid={process.pid}", flush=True)
		return {"launched": True, "pid": process.pid}
	except Exception as exc:
		print(f"[live_refresh_loop] WEATHER_FETCH_LAUNCH_FAILED error={type(exc).__name__}: {exc}", flush=True)
		return {"launched": False, "error": f"{type(exc).__name__}: {exc}"}


# #82 Phase 3: per-game T-window sweeps. CLV's closing line is the last
# pregame price, and a slate-wide cadence structurally misses it for the
# first game of a day and for one-game slates (WNBA's normal case) -- nothing
# is live yet, so the drift cadence is all there is, and a 2h drift point can
# miss the close by an hour. These windows guarantee a full sweep at ~T-75m
# (post-lineup market) and ~T-10m (the close) per game, fired ONLY while the
# sport is not already live: once any of the sport's games is live, the 60s
# live cadence sweeps the whole slate -- including its still-pregame events --
# and the windows would add nothing but cost.
_T_WINDOW_RAMP_SECONDS = 75 * 60
_T_WINDOW_CLOSING_SECONDS = 10 * 60
_COMMENCE_TIMES_CACHE: dict[tuple[str, str], tuple[float, list[tuple[str, float]]]] = {}
_COMMENCE_TIMES_CACHE_TTL_SECONDS = 600.0


def _parse_commence_epoch(value: Any) -> float | None:
	try:
		stamp = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
	except (TypeError, ValueError):
		return None
	if stamp.tzinfo is None:
		return None
	return stamp.timestamp()


def _mlb_commence_times(date_str: str) -> list[tuple[str, float]]:
	token = date_str.replace("-", "_")
	candidates = (
		data_root() / "mlb_source" / "source_artifacts" / "data" / "daily" / "snapshots" / date_str / "oddsapi_game_lines.json",
		data_root() / "mlb_source" / "source_artifacts" / "data" / "market" / "oddsapi" / f"oddsapi_game_lines_{token}.json",
	)
	for path in candidates:
		payload = read_json_file(path)
		games = payload.get("games") if isinstance(payload, dict) else None
		if not isinstance(games, list) or not games:
			continue
		out: list[tuple[str, float]] = []
		for row in games:
			if not isinstance(row, dict):
				continue
			epoch = _parse_commence_epoch(row.get("commence_time"))
			event_id = str(row.get("event_id") or "").strip()
			if epoch is not None and event_id:
				out.append((event_id, epoch))
		if out:
			return out
	return []


def _wnba_schedule_processed_dir() -> Path:
	"""Where the WNBA props refresh's `fetch-schedule` writes `schedule_<season>.json`: WNBA_BETTING_DATA_ROOT (set on
	every refresh role) else the data root's `wnba_source/data`."""
	raw = str(os.environ.get("WNBA_BETTING_DATA_ROOT") or "").strip()
	return (Path(raw) if raw else data_root() / "wnba_source" / "data") / "processed"


def _wnba_commence_times(date_str: str) -> list[tuple[str, float]]:
	# Off vendor since 2026-10-14 (lane wnba-live-commence-times-native, user request). This read the VENDORED
	# vendor/wnba_betting_repo/data/processed/schedule_2026.json, frozen at the vendor pull (ends 2026-09-24), so it
	# returned [] for the whole postseason -- measured on the fleet for 10-09 and for Finals G1 10-17. It now reads the
	# newest schedule_*.json the refresh's fetch-schedule rewrites each run (older snapshots under other names linger),
	# straight from disk: it is a worker-written file, not a state-store key. Same filter (date_est) and same epoch
	# (datetime_utc) as before; one entry per game.
	try:
		candidates = [path for path in _wnba_schedule_processed_dir().glob("schedule_*.json") if path.is_file()]
		newest = max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None
		payload = json.loads(newest.read_text(encoding="utf-8")) if newest is not None else None
	except (OSError, ValueError):
		return []
	rows = payload if isinstance(payload, list) else (payload.get("games") if isinstance(payload, dict) else None)
	if not isinstance(rows, list):
		return []
	out: list[tuple[str, float]] = []
	seen: set[str] = set()
	for row in rows:
		if not isinstance(row, dict):
			continue
		if str(row.get("date_est") or "").strip()[:10] != date_str:
			continue
		epoch = _parse_commence_epoch(row.get("datetime_utc"))
		game_id = str(row.get("game_id") or "").strip()
		if epoch is not None and game_id and game_id not in seen:
			seen.add(game_id)
			out.append((game_id, epoch))
	return out


def _nba_schedule_processed_dir() -> Path:
	"""Where the NBA props refresh's `fetch-schedule` writes `schedule_<season>.json`: NBA_BETTING_DATA_ROOT (set on
	every refresh role) else the data root's `nba_source/data`."""
	raw = str(os.environ.get("NBA_BETTING_DATA_ROOT") or "").strip()
	return (Path(raw) if raw else data_root() / "nba_source" / "data") / "processed"


def _nba_commence_times(date_str: str) -> list[tuple[str, float]]:
	# NBA's T-window provider, added 2026-10-14 (lane nba-t-window-provider, user decision). There was none: the only
	# candidate source was a vendored schedule mirror that did not exist. Since 2026-10-14 the NBA fetch-schedule writes
	# the season in play (schedule_2026_27.* plus the schedule_2025_26 alias, statuses from stats.nba.com), so this
	# reads the newest schedule_*.json there -- the same shape as _wnba_commence_times: date_est filter, datetime_utc
	# epoch, one entry per game. Fails open to [] like every provider here.
	try:
		candidates = [path for path in _nba_schedule_processed_dir().glob("schedule_*.json") if path.is_file()]
		newest = max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None
		payload = json.loads(newest.read_text(encoding="utf-8")) if newest is not None else None
	except (OSError, ValueError):
		return []
	rows = payload if isinstance(payload, list) else (payload.get("games") if isinstance(payload, dict) else None)
	if not isinstance(rows, list):
		return []
	out: list[tuple[str, float]] = []
	seen: set[str] = set()
	for row in rows:
		if not isinstance(row, dict):
			continue
		if str(row.get("date_est") or "").strip()[:10] != date_str:
			continue
		epoch = _parse_commence_epoch(row.get("datetime_utc"))
		game_id = str(row.get("game_id") or "").strip()
		if epoch is not None and game_id and game_id not in seen:
			seen.add(game_id)
			out.append((game_id, epoch))
	return out


def _soccer_commence_times(date_str: str) -> list[tuple[str, float]]:
	"""Kickoff epochs per event, across the leagues in season on `date_str`.

	Soccer is the sport Phase 3 was WRITTEN FOR. The pregame-cadence block
	below records the intent verbatim -- soccer is "a weekly sport whose
	pre-matchday drift is worth 2-3 points a day, so 8h ... the proper
	matchday ramp (T-75/T-10 per game) is Phase 3" -- and an 8h drift
	interval can miss a kickoff by nearly four hours, the widest close-miss
	of any sport here. CLV's close is the last pregame price, so every
	soccer CLV number taken so far rests on whichever drift point happened
	to land.

	Reads the per-league bundle the odds fetcher already writes
	(`fetch_soccer_oddsapi_odds_local.py --out .../api/odds/game_odds_current.csv`)
	and scopes leagues with `active_leagues_for_date` -- the SAME scoping
	`_soccer_has_live_game` above and `_build_soccer_steps` in
	`refresh_odds_sources.py` use. A third spelling of "which leagues are in
	season" is exactly the drift this file must not add.

	NOT filtered to `date_str`, deliberately. That CSV is a CURRENT snapshot
	which can carry fixtures days out, and `_t_window_due_sports` already
	admits only events inside 75 minutes -- so a date filter buys nothing and
	would WRONGLY drop a late kickoff that lands on the next Central date,
	which European fixtures routinely do.

	Fails open to `[]` on any read error, same as every provider here: a
	missing bundle costs precision, never a sweep storm.
	"""
	try:
		from syndicate.features.soccer.sources import active_leagues_for_date
		leagues = active_leagues_for_date(date_str)
	except Exception:
		return []
	# One row per (market, side, book) per event, so the same fixture appears
	# many times; key by event so the provider returns fixtures, not rows.
	by_event: dict[str, float] = {}
	for league in leagues or []:
		path = data_root() / "soccer_source" / str(league) / "api" / "odds" / "game_odds_current.csv"
		try:
			with open(path, "r", encoding="utf-8-sig", newline="") as handle:
				for row in csv.DictReader(handle):
					event_id = str(row.get("event_id") or "").strip()
					if not event_id or event_id in by_event:
						continue
					epoch = _parse_commence_epoch(row.get("commence_time"))
					if epoch is not None:
						by_event[event_id] = epoch
		except (OSError, csv.Error, UnicodeDecodeError):
			continue
	return sorted(by_event.items(), key=lambda item: item[1])


# WHY ONLY THESE FOUR, and what the other four need (nba joined 2026-10-14). Registering a sport here
# is SAFE regardless of ownership -- the caller intersects the due set with
# `resolved_launch_sports`, so a provider for a sport this service does not
# launch can never fire a sweep. What a registration needs is a real
# commence-time SOURCE and a `_LIVE_STATUS_CHECKERS` entry (without the
# checker the sport is never skipped while live, which is cost with no data).
#
#   nba     -- REGISTERED 2026-10-14 (`_nba_commence_times`, lane nba-t-window-provider). It had no source
#              then: the only candidate was a vendored NBA schedule mirror absent from the repo. The native
#              fetch-schedule now writes the season in play (statuses from stats.nba.com), so it reads that.
#   nhl     -- checker exists; needs its scoreboard/schedule commence times.
#   nfl     -- checker exists; `nfl_source/schedule_{season}.csv` carries the
#              slate, and its kickoff column has not been confirmed here.
#   ncaaf   -- checker exists; CFBD `/games` carries kickoffs.
#   ncaab   -- no checker and no in-repo source.
#
# Each is a provider function plus one line, once its source is CONFIRMED to
# exist in production -- not inferred from a filename.
_T_WINDOW_COMMENCE_PROVIDERS = {
	"mlb": _mlb_commence_times,
	"nba": _nba_commence_times,
	"wnba": _wnba_commence_times,
	"soccer": _soccer_commence_times,
}


# Lane `slate-starting-soon-phase`: the five sports above with no dedicated
# provider get one from the SHARED schedule adapter -- the same source the
# fixture clock (`_next_fixture_epoch`) and so the slate phase already trust,
# rather than a per-sport artifact read that could disagree with it. Only while
# `SYNDICATE_SLATE_STARTING_SOON_ENABLED` is on. NCAAB has no live checker, so
# it is not skipped while live; `_slate_phase.t_window_force_allowed` in the
# tick is what bounds that cost on a many-game slate.
_T_WINDOW_SCHEDULE_SPORTS: tuple[str, ...] = ("nfl", "ncaaf", "nba", "nhl", "ncaab", "wncaab")


def _t_window_sports() -> list[str]:
	sports = list(_T_WINDOW_COMMENCE_PROVIDERS)
	if _slate_phase.starting_soon_enabled():
		sports.extend(sport for sport in _T_WINDOW_SCHEDULE_SPORTS if sport not in _T_WINDOW_COMMENCE_PROVIDERS)
	return sports


def _t_window_provider(sport: str):
	provider = _T_WINDOW_COMMENCE_PROVIDERS.get(sport)
	if provider is None and sport in _T_WINDOW_SCHEDULE_SPORTS and _slate_phase.starting_soon_enabled():
		# `fetch_schedule_for_date` resolved at call time so tests can patch it here.
		return lambda date_str: _slate_phase.schedule_commence_times(sport, date_str, fetch=fetch_schedule_for_date)
	return provider


def _commence_times_cached(sport: str, date_str: str, *, now_epoch: float) -> list[tuple[str, float]]:
	key = (sport, date_str)
	cached = _COMMENCE_TIMES_CACHE.get(key)
	if cached is not None and (now_epoch - cached[0]) < _COMMENCE_TIMES_CACHE_TTL_SECONDS:
		return cached[1]
	provider = _t_window_provider(sport)
	times: list[tuple[str, float]] = []
	if provider is not None:
		try:
			times = provider(date_str)
		except Exception:
			times = []
	_COMMENCE_TIMES_CACHE[key] = (now_epoch, times)
	if len(_COMMENCE_TIMES_CACHE) > 16:
		_COMMENCE_TIMES_CACHE.clear()
	return times


def _t_window_markers_path() -> Path:
	return _meta_dir() / "t_window_sweeps.json"


def _read_t_window_markers(date_str: str) -> dict[str, float]:
	payload = read_json_file(_t_window_markers_path())
	if not isinstance(payload, dict) or str(payload.get("date") or "") != date_str:
		return {}
	markers = payload.get("markers")
	out: dict[str, float] = {}
	if isinstance(markers, dict):
		for key, epoch in markers.items():
			try:
				out[str(key)] = float(epoch)
			except (TypeError, ValueError):
				continue
	return out


def _record_t_window_markers(date_str: str, new_markers: dict[str, float]) -> None:
	try:
		markers = _read_t_window_markers(date_str)
		markers.update(new_markers)
		write_json_file(_t_window_markers_path(), {"date": date_str, "markers": markers})
	except Exception as exc:
		print(f"[live_refresh_loop] T_WINDOW_MARKER_WRITE_FAILED error={type(exc).__name__}: {exc}", flush=True)


def _t_window_due_sports(*, now_epoch: float, date_str: str) -> dict[str, dict[str, float]]:
	"""{sport: {marker: epoch}} for T-windows due RIGHT NOW.

	A window is due when a game starts within it and no sweep has been
	credited to that (game, window) yet. Live sports are skipped entirely --
	their slate-wide live cadence already covers every event, pregame ones
	included. Everything fails open to "nothing due": a missing schedule
	artifact costs precision, never a sweep storm.
	"""
	due: dict[str, dict[str, float]] = {}
	for sport in _t_window_sports():
		checker = _LIVE_STATUS_CHECKERS.get(sport)
		try:
			if checker is not None and checker(date_str):
				continue
		except Exception:
			continue
		times = _commence_times_cached(sport, date_str, now_epoch=now_epoch)
		if not times:
			continue
		markers = _read_t_window_markers(date_str)
		sport_due: dict[str, float] = {}
		for event_id, start_epoch in times:
			seconds_to_start = start_epoch - now_epoch
			if seconds_to_start <= 0:
				continue
			if seconds_to_start <= _T_WINDOW_CLOSING_SECONDS:
				# Inside T-10 only the closing window may fire. A plain elif
				# let a game whose closing sweep had already run fall through
				# and arm a spurious ramp sweep -- caught by test.
				if f"{sport}:closing:{event_id}" not in markers:
					sport_due[f"{sport}:closing:{event_id}"] = now_epoch
			elif seconds_to_start <= _T_WINDOW_RAMP_SECONDS and f"{sport}:ramp:{event_id}" not in markers:
				sport_due[f"{sport}:ramp:{event_id}"] = now_epoch
		if sport_due:
			due[sport] = sport_due
	return due


# #107. _launch_market_tier (whole-tick, "lines_props" only when NOTHING
# on the whole slate is live) used to compute a tier passed to
# launch_refresh_run's market_tier kwarg, which flowed all the way down to
# refresh_mlb_oddsapi.py's --market-tier flag -- consumed only by
# fetch_live_odds_incremental, itself only reachable when fast_mode is
# true, which requires refresh_mlb_oddsapi.py's own --mode flag to be
# "fast". render.yaml pins SYNDICATE_LIVE_ODDS_REFRESH_MODE=full on all
# three services, and the actual caller (refresh_odds_sources.py's
# _build_mlb_steps) never even passed --mode to that script at all, so
# args.mode there could only ever be its own "full" default regardless of
# any env var. Confirmed dead end to end; removed along with
# fetch_live_odds_incremental itself. Superseded by event scoping
# (fetch_mlb_oddsapi_local.py's per-game hot/cold decision, not a single
# whole-slate flag) and the props cadence cache on top of it.


# #15 Phase 1: per-sport pregame sweep intervals. Defaults encode the
# per-sport rules agreed 2026-07-27: daily sports drift-sample every 2h
# pregame (full sweeps, so the midday PROP samples ride along); soccer is a
# weekly sport whose pre-matchday drift is worth 2-3 points a day, so 8h.
# On matchday soccer's games go live and the live cadence takes over; the
# proper matchday ramp (T-75/T-10 per game) is Phase 3.
_PREGAME_SWEEP_INTERVAL_DEFAULTS = {"soccer": 8 * 3600}
_PREGAME_SWEEP_INTERVAL_FALLBACK = 2 * 3600


# `#440` Phase 1a/1b: FIXTURE-AWARE pregame cadence.
#
# The constants above are elapsed-time. Measured 2026-08-15 (`#440` Phase 0/H1,
# `reports/kickoff_census/latest.json`): across 9 European soccer leagues, n=200,
# **0.0%** of kickoffs fall in the 18:00-01:00 CT band and NONE at any hour after
# 14:00 CT -- yet those leagues sweep in every hour, including MLB's evening peak,
# because an 8h elapsed timer knows nothing about kickoffs. 61% of the soccer
# refreshes during 18-22Z were serving fixtures 2+ days away.
#
# THE GATE IS TIME-TO-NEXT-FIXTURE, NEVER THE CLOCK. H1 also corrected the band
# table this plan first guessed (European soccer is 05:00-14:00 CT, not
# 01:00-09:00, and US fixtures start at 11:00, so an 11:00-14:00 contested band
# exists). A clock rule would also break MLS, whose kickoffs ARE in the US
# evening -- 94.6% of 111.
_FIXTURE_TIER_SECONDS: tuple[tuple[float, int, str], ...] = (
	(3 * 3600.0, 0, "imminent_handoff_to_t_window"),   # < 3h: the T-75/T-10 ramp owns it
	(12 * 3600.0, 2 * 3600, "near"),                   # 3-12h
	(48 * 3600.0, 8 * 3600, "mid"),                    # 12-48h
	(float("inf"), 24 * 3600, "far"),                  # > 48h: heartbeat only
)

# Deliberately OFF by default -- the dark-launch posture every other behaviour
# change in this file uses (`_mlb_daily_sim_enabled`, `_look_ahead_enabled`).
# Flip on per service once the `branch-overlap-baseline-watch` distribution has
# a BEFORE to compare against.
def _fixture_aware_cadence_enabled() -> bool:
	return _env_bool("SYNDICATE_PREGAME_FIXTURE_AWARE_CADENCE", default=False)


def _league_scoped_cadence_enabled() -> bool:
	"""`#440` Phase 1c. A SEPARATE flag from 1b, deliberately.

	1b (sport-level tiers) is already enabled on refresh-worker and verified. If
	1c shared that flag, turning 1c off after an incident would also turn off a
	working 1b, and the rollback would be blamed on the wrong change. Separate
	flags are what make one-change-per-deploy actually possible here.
	"""
	return _env_bool("SYNDICATE_PREGAME_LEAGUE_SCOPED_CADENCE", default=False)


# Bounded at 4 days deliberately: the widest tier boundary is 48h, so anything
# past ~2 days is already "far" and scanning further buys no decision. An
# unbounded look-ahead is the shape that produced the 2026-07-25 OOM elsewhere in
# this file.
_NEXT_FIXTURE_LOOKAHEAD_DAYS = 4

# Sports the fixture gate must NOT touch yet. See the exclusion branch in
# `_pregame_sweep_interval_for_tick` for the measurement -- soccer's sport-level
# fixture clock is the minimum across ten leagues, which makes the gate
# counterproductive until per-league scoping (plan step 1c) lands.
_FIXTURE_CADENCE_EXCLUDED_SPORTS: frozenset[str] = frozenset({"soccer"})
_NEXT_FIXTURE_CACHE: dict[str, tuple[float, float | None]] = {}
_NEXT_FIXTURE_CACHE_TTL_SECONDS = 900.0


def _next_fixture_epoch(sport: str, *, now_epoch: float) -> float | None:
	"""Epoch of this sport's next fixture, or None if none inside the window.

	Goes through `fetch_schedule_for_date`, which already covers 7 of the 8
	sports and is TTL-cached -- rather than re-reading each sport's schedule
	artifact by hand, which is how the two would drift apart.

	SHORT-CIRCUITS ON THE FIRST DATE THAT YIELDS A FUTURE FIXTURE. A sport with a
	game today costs one lookup; only a genuinely idle sport pays the full scan,
	and an idle sport is exactly the one whose answer ("far") is stable enough to
	cache. Own cache on top of the adapter's, because the miss path here is N
	adapter calls, not one.
	"""
	sport = str(sport or "").strip().lower()
	cached = _NEXT_FIXTURE_CACHE.get(sport)
	if cached is not None and (now_epoch - cached[0]) < _NEXT_FIXTURE_CACHE_TTL_SECONDS:
		return cached[1]

	found: float | None = None
	base = central_datetime_from_epoch(now_epoch).date()
	for offset in range(0, _NEXT_FIXTURE_LOOKAHEAD_DAYS + 1):
		date_str = (base + timedelta(days=offset)).isoformat()
		try:
			events = fetch_schedule_for_date(sport, date_str)
		except Exception:
			# One unreadable date must not decide the whole answer; keep scanning.
			continue
		for event in events or []:
			try:
				epoch = event.start_time_epoch()
			except Exception:
				epoch = None
			if epoch is None or epoch <= now_epoch:
				continue
			if found is None or epoch < found:
				found = epoch
		if found is not None:
			break

	if len(_NEXT_FIXTURE_CACHE) > 16:
		_NEXT_FIXTURE_CACHE.clear()
	_NEXT_FIXTURE_CACHE[sport] = (now_epoch, found)
	return found


def _fixture_aware_interval_seconds(sport: str, *, now_epoch: float) -> tuple[int | None, str]:
	"""(interval, reason) from time-to-next-fixture, or (None, reason) to defer.

	UNKNOWN MUST NOT DEFAULT PERMISSIVE, and it must not default silent either.
	When the next fixture cannot be resolved this returns the MIDDLE tier with a
	named reason rather than the fastest (which would keep the very sweeps this
	exists to remove) or the slowest (which would starve a sport whose schedule
	artifact merely went missing). Both failure directions are real; the middle
	is the only one that is wrong by a bounded amount either way.
	"""
	try:
		next_epoch = _next_fixture_epoch(sport, now_epoch=now_epoch)
	except Exception as exc:
		return _PREGAME_SWEEP_INTERVAL_FALLBACK, f"unresolved_exception:{type(exc).__name__}"
	if next_epoch is None:
		return _PREGAME_SWEEP_INTERVAL_FALLBACK, "unresolved_no_fixture_found"
	seconds_out = float(next_epoch) - float(now_epoch)
	if seconds_out <= 0:
		# A fixture already under way is the LIVE path's business, not pregame's.
		return None, "fixture_in_progress"
	for ceiling, interval, label in _FIXTURE_TIER_SECONDS:
		if seconds_out < ceiling:
			if interval <= 0:
				return None, f"{label}:{int(seconds_out)}s"
			return interval, f"{label}:{int(seconds_out / 3600)}h_out"
	return _PREGAME_SWEEP_INTERVAL_FALLBACK, "unreachable_tier"


# ---------------------------------------------------------------------------
# `#440` Phase 1c -- PER-LEAGUE soccer cadence.
#
# WHY THIS EXISTS AT ALL: `_next_fixture_epoch` resolves ONE clock per sport, but
# soccer's "sport" is ten leagues on ten calendars, so the gap it returns is the
# MINIMUM across all of them and is therefore almost always small. Modelled over
# 336 hours against the real 2026 fixture lists, the 24h tier was reached in
# 0.0% of sport-hours versus 49.3% of LEAGUE-hours. That difference is the whole
# feature; at sport granularity the gate made soccer WORSE (+69% sweeps/day).
#
# THE ENABLING DETAIL, measured 2026-08-16: soccer events returned by
# `fetch_schedule_for_date` carry NO league attribute -- but `event_id` is
# league-prefixed (`'la_liga:401882923'`). So the per-league clock is derivable
# here, without touching any soccer-owned module. That matters beyond tidiness:
# `build_soccer_artifacts.py` and `run_live_odds_refresh_worker.py` are claimed
# by OPEN lane `refresh-worker-oom-recurrence`, and needing neither is what keeps
# this change collision-free.
_LEAGUE_SCOPED_SPORTS: frozenset[str] = frozenset({"soccer"})
_NEXT_FIXTURE_BY_LEAGUE_CACHE: dict[str, tuple[float, dict[str, float]]] = {}


def _league_from_event_id(event_id: object) -> str | None:
	"""`'la_liga:401882923'` -> `'la_liga'`. None when unprefixed.

	Returning None rather than guessing is deliberate: an unprefixed id means the
	adapter changed shape, and inventing a league would silently bucket every
	fixture under one name -- which reads exactly like "one league has a kickoff
	in 20 minutes" and would pin the whole sport to the fastest tier.
	"""
	text = str(event_id or "").strip()
	if ":" not in text:
		return None
	league = text.split(":", 1)[0].strip().lower()
	return league or None


def _next_fixture_epoch_by_league(sport: str, *, now_epoch: float) -> dict[str, float]:
	"""{league: epoch of its next fixture} inside the lookahead window.

	Unlike `_next_fixture_epoch` this must NOT short-circuit on the first date
	that yields a fixture: MLS having a game tonight says nothing about when
	la_liga next plays, and stopping early would leave every other league absent
	-- which the caller cannot distinguish from "no fixture", the permissive
	answer. Scans the full bounded window and keeps the earliest per league.
	"""
	sport = str(sport or "").strip().lower()
	cached = _NEXT_FIXTURE_BY_LEAGUE_CACHE.get(sport)
	if cached is not None and (now_epoch - cached[0]) < _NEXT_FIXTURE_CACHE_TTL_SECONDS:
		return dict(cached[1])

	found: dict[str, float] = {}
	base = central_datetime_from_epoch(now_epoch).date()
	for offset in range(0, _NEXT_FIXTURE_LOOKAHEAD_DAYS + 1):
		date_str = (base + timedelta(days=offset)).isoformat()
		try:
			events = fetch_schedule_for_date(sport, date_str)
		except Exception:
			# One unreadable date must not decide the whole answer; keep scanning.
			continue
		for event in events or []:
			league = _league_from_event_id(getattr(event, "event_id", None))
			if league is None:
				continue
			try:
				epoch = event.start_time_epoch()
			except Exception:
				epoch = None
			if epoch is None or epoch <= now_epoch:
				continue
			current = found.get(league)
			if current is None or epoch < current:
				found[league] = float(epoch)

	if len(_NEXT_FIXTURE_BY_LEAGUE_CACHE) > 8:
		_NEXT_FIXTURE_BY_LEAGUE_CACHE.clear()
	_NEXT_FIXTURE_BY_LEAGUE_CACHE[sport] = (now_epoch, dict(found))
	return dict(found)


# `#520`. HOW LONG AFTER KICKOFF A FIXTURE IS STILL PLAYING.
#
# Needed because `_next_fixture_epoch_by_league` answers "when does this league
# NEXT play", and to do that it must discard fixtures that have already started
# (`epoch <= now_epoch: continue`). That is correct for its own question and
# catastrophic for this one: a league whose match is UNDER WAY contributes no
# clock at all, so it is absent from `_due_leagues_for_sport`'s candidate set --
# not due, not skipped, invisible. `_league_interval_from_epoch`'s
# `fixture_in_progress` branch is therefore unreachable from that caller, and the
# leagues the board most needs a fresh price for are precisely the ones the scope
# excludes.
#
# Measured 2026-08-22 21:13:37Z: primeira_liga had a match live
# (`live_state_2026-08-22.json (1 live games, 3 box scores)`) while the launched
# command read `--soccer-leagues mls`. Soccer's board quote age p50 was 23,941s
# (6.7h), max 49,626s (13.8h), against a 900s `LIVE_MARKET_MAX_AGE_SECONDS` --
# so every live soccer row was being deleted by `opportunity_gate` for staleness
# that this scope caused.
#
# A WINDOW, NOT AN END TIME, because the schedule adapter gives kickoffs and not
# final whistles. Sized to the longest ordinary match plus its overhead: 90' +
# half-time + stoppage + a delay margin. Erring long costs one league's refresh
# for a while after it finishes; erring short costs the price during play, which
# is the whole point.
_IN_PROGRESS_FIXTURE_WINDOW_DEFAULTS: dict[str, int] = {"soccer": int(3.5 * 3600)}
_IN_PROGRESS_FIXTURE_WINDOW_FALLBACK = 4 * 3600


def _in_progress_fixture_window_seconds(sport: str) -> int:
	sport = str(sport or "").strip().lower()
	raw = str(os.environ.get(f"SYNDICATE_IN_PROGRESS_FIXTURE_WINDOW_SECONDS_{sport.upper()}") or "").strip()
	if not raw:
		raw = str(os.environ.get("SYNDICATE_IN_PROGRESS_FIXTURE_WINDOW_SECONDS") or "").strip()
	try:
		value = int(raw) if raw else int(
			_IN_PROGRESS_FIXTURE_WINDOW_DEFAULTS.get(sport, _IN_PROGRESS_FIXTURE_WINDOW_FALLBACK)
		)
	except ValueError:
		value = int(_IN_PROGRESS_FIXTURE_WINDOW_DEFAULTS.get(sport, _IN_PROGRESS_FIXTURE_WINDOW_FALLBACK))
	return max(0, value)


def _in_progress_leagues_for_sport(sport: str, *, now_epoch: float) -> set[str]:
	"""Leagues with a fixture that has KICKED OFF and is plausibly still running.

	The mirror image of `_next_fixture_epoch_by_league`, over the same events and
	the same league-prefixed `event_id`, keeping exactly what that function throws
	away. Two dates rather than one: a fixture that kicked off late yesterday
	local can still be inside the window now.

	Returns a set rather than a clock because there is nothing to rank -- a league
	playing right now is due, full stop, and no cadence tier applies to it.

	Never raises. An unreadable date is skipped, matching
	`_next_fixture_epoch_by_league`; an empty result is the same answer as "no
	league is playing", which is the SAFE direction here because this only ever
	ADDS leagues to a scope. Nothing it returns can narrow one.
	"""
	sport = str(sport or "").strip().lower()
	window = _in_progress_fixture_window_seconds(sport)
	if window <= 0:
		return set()
	live: set[str] = set()
	base = central_datetime_from_epoch(now_epoch).date()
	for offset in (-1, 0):
		date_str = (base + timedelta(days=offset)).isoformat()
		try:
			events = fetch_schedule_for_date(sport, date_str)
		except Exception:
			continue
		for event in events or []:
			league = _league_from_event_id(getattr(event, "event_id", None))
			if league is None:
				continue
			if league in live:
				continue
			try:
				epoch = event.start_time_epoch()
			except Exception:
				epoch = None
			if epoch is None:
				continue
			elapsed = float(now_epoch) - float(epoch)
			if 0.0 <= elapsed <= float(window):
				live.add(league)
	return live


def _sport_has_in_progress_fixture(sport: str, *, now_epoch: float) -> bool:
	"""Is ANY fixture of this sport inside its in-progress window right now?

	The sport-granularity twin of `_in_progress_leagues_for_sport`, and
	deliberately NOT `_LIVE_STATUS_CHECKERS[sport]`: that registry's fallback is
	`_espn_has_live_game`, which shells out to a helper script with a 12s timeout
	on every call. Running it once per dropped sport per 60s tick, purely to emit
	a warning, would cost more than the refresh it is warning about. This reads
	the same TTL-cached schedule the cadence ladder already reads, and costs
	nothing new.

	Approximate on purpose. A postponed fixture reads as in progress for a few
	hours, which is the right error for something whose only job is to say
	"look at this".
	"""
	window = _in_progress_fixture_window_seconds(sport)
	if window <= 0:
		return False
	base = central_datetime_from_epoch(now_epoch).date()
	for offset in (-1, 0):
		date_str = (base + timedelta(days=offset)).isoformat()
		try:
			events = fetch_schedule_for_date(sport, date_str)
		except Exception:
			continue
		for event in events or []:
			try:
				epoch = event.start_time_epoch()
			except Exception:
				continue
			if epoch is None:
				continue
			if 0.0 <= (float(now_epoch) - float(epoch)) <= float(window):
				return True
	return False


def _artifact_live_leagues_for_sport(sport: str, date_str: str) -> set[str]:
	"""Leagues whose OWN live-state artifact says a match is in progress.

	A second, independent signal on top of the kickoff window, and a stronger one:
	it reflects what actually happened rather than what was scheduled, so it keeps
	a delayed or long-running match in scope past the window and does not depend on
	the schedule adapter being readable.

	ARTIFACT ONLY -- no per-league ESPN fallback. `_soccer_has_live_game` already
	pays that cost at sport granularity and short-circuits on the first live
	league; doing it here would turn one call into one per league, every tick, to
	answer a question the kickoff window above already answers for free. This is
	the cheap corroborating read, not the primary one.
	"""
	sport = str(sport or "").strip().lower()
	if sport != "soccer":
		return set()
	try:
		from syndicate.features.soccer.sources import active_leagues_for_date

		leagues = active_leagues_for_date(date_str)
	except Exception:
		return set()
	live: set[str] = set()
	for league in leagues or ():
		normalized = str(league or "").strip().lower()
		if not normalized:
			continue
		try:
			if _soccer_has_live_game_via_artifact(normalized, date_str):
				live.add(normalized)
		except Exception:
			continue
	return live


def _live_now_leagues_for_sport(sport: str, *, now_epoch: float, date_str: str | None = None) -> set[str]:
	"""Union of both liveness signals. The set that must never be scoped out."""
	resolved_date = str(date_str or central_today_iso())
	found: set[str] = set()
	try:
		found |= _in_progress_leagues_for_sport(sport, now_epoch=now_epoch)
	except Exception:
		pass
	try:
		found |= _artifact_live_leagues_for_sport(sport, resolved_date)
	except Exception:
		pass
	return found


def _league_interval_from_epoch(next_epoch: float | None, *, now_epoch: float) -> tuple[int | None, str]:
	"""Tier lookup for ONE league. Same ladder as the sport-level path.

	Shares `_FIXTURE_TIER_SECONDS` on purpose: two ladders that drift apart would
	make `sport=soccer` and `league=mls` disagree about what "near" means.
	"""
	if next_epoch is None:
		# UNKNOWN IS THE MIDDLE TIER, NAMED -- not the fastest (which keeps the
		# sweeps this exists to remove) and not the slowest (which would starve a
		# league whose schedule artifact merely went missing).
		return _PREGAME_SWEEP_INTERVAL_FALLBACK, "unresolved_no_fixture_found"
	seconds_out = float(next_epoch) - float(now_epoch)
	if seconds_out <= 0:
		return None, "fixture_in_progress"
	for ceiling, interval, label in _FIXTURE_TIER_SECONDS:
		if seconds_out < ceiling:
			if interval <= 0:
				return None, f"{label}:{int(seconds_out)}s"
			return interval, f"{label}:{int(seconds_out / 3600)}h_out"
	return _PREGAME_SWEEP_INTERVAL_FALLBACK, "unreachable_tier"


def _due_league_scope_text(sport: str, *, now_epoch: float | None = None) -> str | None:
	"""Comma-joined due leagues for `--soccer-leagues`, or None for "all".

	None on EVERY uncertain path -- flag off, not a league-scoped sport, nothing
	resolved, or any exception. None means the launch keeps today's behaviour of
	refreshing every active league. The opposite default would let a transient
	schedule-read failure silently narrow a refresh to a subset, which looks
	identical to a league that has no fixtures and would go unnoticed for days.
	"""
	sport = str(sport or "").strip().lower()
	if sport not in _LEAGUE_SCOPED_SPORTS or not _league_scoped_cadence_enabled():
		return None
	try:
		due, _ = _due_leagues_for_sport(
			sport,
			now_epoch=float(now_epoch if now_epoch is not None else time.time()),
			markers=_read_pregame_sport_sweep_epochs(),
		)
	except Exception as exc:
		print(
			f"[live_refresh_loop] LEAGUE_SCOPE_UNRESOLVED sport={sport} "
			f"error={type(exc).__name__}: {exc} -- launching all leagues",
			flush=True,
		)
		return None
	return ",".join(due) if due else None


def _league_marker_key(sport: str, league: str) -> str:
	"""Marker key for one league. Namespaced so it cannot collide with a sport.

	`soccer:mls` rather than `mls`: the epoch map is shared with the per-sport
	markers, and a bare league name would be indistinguishable from a sport slug
	if a league were ever named like one.
	"""
	return f"{str(sport).strip().lower()}:{str(league).strip().lower()}"


def _due_leagues_for_sport(
	sport: str,
	*,
	now_epoch: float,
	markers: Mapping[str, float] | None = None,
	leagues: Iterable[str] | None = None,
) -> tuple[list[str], dict[str, str]]:
	"""(leagues due to sweep now, {league: reason}) for a league-scoped sport.

	FAIL-OPEN PER LEAGUE, matching `_filter_sports_for_pregame_sweep`'s rules: a
	league with no marker sweeps, and a league whose interval resolves to None
	(imminent, or already kicked off) sweeps. Only "resolved to an interval AND
	swept inside it" is dropped.

	Returns EVERY league's reason, not just the due ones, so the caller can print
	why a league was skipped. A cadence gate that drops a league silently is
	indistinguishable from a league that stopped having fixtures -- the failure
	this file keeps re-shipping.
	"""
	sport = str(sport or "").strip().lower()
	marker_map = dict(markers or {})
	by_league = _next_fixture_epoch_by_league(sport, now_epoch=now_epoch)
	if leagues is None:
		candidates = sorted(by_league)
	else:
		candidates = sorted({str(x).strip().lower() for x in leagues if str(x).strip()})

	# `#520`. LIVE LEAGUES ARE UNIONED IN, NOT FILTERED FROM `candidates`.
	#
	# They have to be: `by_league` is built from FUTURE fixtures only, so a league
	# whose match is under way is not in `candidates` at all and no amount of
	# per-league tier logic below can reach it. This is the one path that puts it
	# back, and it is deliberately unconditional -- a league that is playing is
	# due every tick, with no marker check and no interval, because 60s is the
	# cadence a moving live price needs and `LIVE_MARKET_MAX_AGE_SECONDS` (900s)
	# deletes anything slower from the board outright.
	live_now = _live_now_leagues_for_sport(sport, now_epoch=now_epoch)
	if leagues is not None:
		# An explicit league list is a caller's scope, not a suggestion; never
		# widen past it. Only the unscoped call (the real launch path) grows.
		live_now &= set(candidates)

	due: list[str] = []
	reasons: dict[str, str] = {}
	for league in sorted(set(candidates) | live_now):
		if league in live_now:
			due.append(league)
			reasons[league] = "due:live_now"
			continue
		interval, reason = _league_interval_from_epoch(by_league.get(league), now_epoch=now_epoch)
		if interval is None or interval <= 0:
			due.append(league)
			reasons[league] = f"due:{reason}"
			continue
		last = marker_map.get(_league_marker_key(sport, league))
		try:
			last_epoch = float(last) if last is not None else None
		except Exception:
			last_epoch = None
		if last_epoch is None:
			due.append(league)
			reasons[league] = f"due:no_marker:{reason}"
			continue
		age = float(now_epoch) - last_epoch
		if age >= float(interval):
			due.append(league)
			reasons[league] = f"due:{reason}:age={int(age)}s>={interval}s"
		else:
			reasons[league] = f"skip:{reason}:age={int(age)}s<{interval}s"
	return due, reasons


def _pregame_sweep_interval_seconds(sport: str) -> int:
	"""The BASELINE elapsed-time interval. Deliberately unchanged by `#440`.

	DO NOT layer the fixture gate in here. This function has a second caller --
	`recommendation_engine._staleness_ceiling_seconds` multiplies it by 3 to get a
	RECOMMENDATION STALENESS CEILING, which is a different concept that happens to
	share a number. Raising soccer to a 24h heartbeat here would silently raise
	that ceiling to 72h, so a three-day-old recommendation would read as fresh.
	The fixture gate therefore lives in `_pregame_sweep_interval_for_tick` below,
	which only the sweep cadence calls.
	"""
	sport = str(sport or "").strip().lower()
	raw = str(os.environ.get(f"SYNDICATE_PREGAME_SWEEP_INTERVAL_SECONDS_{sport.upper()}") or "").strip()
	if not raw:
		raw = str(os.environ.get("SYNDICATE_PREGAME_SWEEP_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw) if raw else int(_PREGAME_SWEEP_INTERVAL_DEFAULTS.get(sport, _PREGAME_SWEEP_INTERVAL_FALLBACK))
	except Exception:
		value = int(_PREGAME_SWEEP_INTERVAL_DEFAULTS.get(sport, _PREGAME_SWEEP_INTERVAL_FALLBACK))
	return max(0, value)


def _pregame_sweep_interval_for_tick(sport: str, *, now_epoch: float | None = None) -> int:
	"""The sweep interval, shortened while the sport's slate starts soon.

	Lane `slate-starting-soon-phase`. The fixture ladder's `< 3h` tier hands off to
	the T-75/T-10 ramp, which has providers for mlb/wnba/soccer only, so for every
	other sport `_fixture_aware_interval_seconds` returned None and the resolver
	fell back to the flat 2h baseline -- NFL swept LESS often inside T-3h than
	the ladder meant. Starting soon can only SHORTEN an interval
	(`slate_phase.apply_starting_soon_interval`), so every override and escape
	hatch below keeps working; flag off returns the base interval untouched.
	"""
	base = _pregame_sweep_interval_for_tick_base(sport, now_epoch=now_epoch)
	if not _slate_phase.starting_soon_enabled():
		return base
	normalized = str(sport or "").strip().lower()
	phase = _slate_phase.current_phase(normalized, now_epoch=now_epoch, need_live=False)
	resolved, reason = _slate_phase.apply_starting_soon_interval(normalized, base, phase)
	if reason:
		print(
			f"[live_refresh_loop] FIXTURE_CADENCE sport={normalized} interval={resolved} reason={reason} base={base}",
			flush=True,
		)
	return resolved


def _pregame_sweep_interval_for_tick_base(sport: str, *, now_epoch: float | None = None) -> int:
	"""What the SWEEP CADENCE should use for this sport right now (`#440` Phase 1b).

	The one place the fixture gate applies. Scoped to this caller on purpose --
	see `_pregame_sweep_interval_seconds` for the staleness-ceiling coupling that
	makes a shared implementation wrong.
	"""
	sport = str(sport or "").strip().lower()
	explicit = str(os.environ.get(f"SYNDICATE_PREGAME_SWEEP_INTERVAL_SECONDS_{sport.upper()}") or "").strip()
	if not explicit:
		explicit = str(os.environ.get("SYNDICATE_PREGAME_SWEEP_INTERVAL_SECONDS") or "").strip()
	if explicit:
		# AN EXPLICIT ENV VALUE STILL WINS, deliberately: the per-sport override is
		# the documented escape hatch for the incident where this gate misbehaves,
		# so the gate must not be able to override the thing that turns it off.
		return _pregame_sweep_interval_seconds(sport)
	if sport in _FIXTURE_CADENCE_EXCLUDED_SPORTS:
		# SOCCER IS EXCLUDED, AND THE MEASUREMENT SAYS SO -- this gate makes it
		# WORSE, not better, at sport granularity.
		#
		# `_next_fixture_epoch` resolves ONE fixture clock per sport, but soccer's
		# "sport" is ten leagues on ten different calendars, so the gap it returns
		# is the MINIMUM across all of them and is therefore almost always small.
		# Modelled over 336 hours against the real 2026 fixture lists:
		#
		#     sport granularity   24h tier reached in   0.0% of hours
		#                         -> 5.08 sweeps/day against 3.00 today  (+69%)
		#     per-league          24h tier reached in  49.3% of league-hours
		#                         -> 3.03 sweeps/day per league  (flat, redistributed)
		#
		# So the benefit for soccer lives ENTIRELY in per-league scoping (plan step
		# 1c), and applying the gate before that lands would increase both the call
		# volume and the very MLB-peak overlap this lane exists to remove. 1c is
		# blocked on lane `soccer-model-coverage` holding the soccer scripts.
		#
		# The single-league sports are unaffected by this and are why the gate is
		# still worth shipping: mlb 12.00 -> 5.45/day, wnba 12.00 -> 5.83,
		# nfl_preseason 12.00 -> 3.56.
		#
		# REMOVE THIS EXCLUSION AS PART OF 1c, not before, and re-run the model.
		print(f"[live_refresh_loop] FIXTURE_CADENCE sport={sport} interval=baseline reason=excluded_pending_per_league_scoping", flush=True)
		return _pregame_sweep_interval_seconds(sport)
	if _fixture_aware_cadence_enabled():
		resolved, reason = _fixture_aware_interval_seconds(
			sport, now_epoch=float(now_epoch if now_epoch is not None else time.time())
		)
		# Printed, not silent: a cadence gate that changes an interval without
		# saying why is indistinguishable from a sport that simply stopped
		# sweeping -- the failure this file keeps re-shipping.
		print(f"[live_refresh_loop] FIXTURE_CADENCE sport={sport} interval={resolved} reason={reason}", flush=True)
		if resolved is not None:
			return max(0, int(resolved))
	return _pregame_sweep_interval_seconds(sport)


def _pregame_sport_sweep_epochs_path() -> Path:
	return _meta_dir() / "last_pregame_sweep_by_sport.json"


def _read_pregame_sport_sweep_epochs() -> dict[str, float]:
	payload = read_json_file(_pregame_sport_sweep_epochs_path())
	out: dict[str, float] = {}
	if isinstance(payload, dict):
		for sport, epoch in payload.items():
			try:
				out[str(sport).strip().lower()] = float(epoch)
			except (TypeError, ValueError):
				continue
	return out


def _rewind_pregame_sport_sweep_epochs(prior: dict[str, float], sports: list[str]) -> None:
	"""Undo the record-first stamp for sports whose launch produced NO run.

	WHY THIS EXISTS. `_record_pregame_sport_sweep_epochs` is called BEFORE the
	launch on purpose -- its own comment: "a launch that dies costs one skipped
	interval instead of a duplicate sweep. A missed refresh is self-correcting
	on the next tick." That trade is correct for a FAST-cadence sport: mlb
	relaunches every ~90s, so a died launch costs 90s and genuinely
	self-corrects.

	IT IS NOT CORRECT FOR A SLOW-CADENCE SPORT. Measured on production
	2026-09-25: nhl's interval is 7200s, its 19:24:30Z launch reported
	`sports=mlb,nhl` and NO run was created (every second from 19:24:15 to
	19:24:44 probed; two runs, wnba and ncaaf, neither with nhl). The marker
	advanced anyway, so "one skipped interval" was TWO HOURS -- and because
	mlb/ncaaf hold a refresh in flight almost continuously during a live slate,
	nhl's rare slot collides nearly every time. Its collector had produced
	nothing since 15:44:17Z and its board carried ZERO rows on a four-game
	night. That is starvation, not a skipped tick.

	SAFE BECAUSE THE DUPLICATE GUARD IS SOMEWHERE ELSE. `#20`'s protection is
	`_record_odds_refresh_launch`, a single GLOBAL marker written before any of
	this and read independently. The per-sport epochs are cadence only, so
	restoring them cannot reintroduce a concurrent sweep -- it only lets a sport
	be due again on the next tick, where the global guard still decides whether
	anything launches at all.

	Rewinding rather than never-stamping keeps record-first intact for the
	window where the outcome is unknown.
	"""
	try:
		existing = _read_pregame_sport_sweep_epochs()
		restored: list[str] = []
		for sport in sports:
			normalized = str(sport).strip().lower()
			was = prior.get(normalized)
			if was is None:
				# No prior marker: the sport has never swept. Removing the key
				# restores exactly that, rather than inventing an epoch.
				if existing.pop(normalized, None) is not None:
					restored.append(f"{normalized}=never")
			elif existing.get(normalized) != was:
				existing[normalized] = float(was)
				restored.append(f"{normalized}={int(was)}")
		if restored:
			write_json_file(_pregame_sport_sweep_epochs_path(), existing)
			print(
				f"[live_refresh_loop] PREGAME_CADENCE_MARKER_REWOUND {' '.join(sorted(restored))}",
				flush=True,
			)
	except Exception as exc:
		# Failing to rewind leaves the old behaviour (one skipped interval),
		# which is the pre-existing bug and not a new one.
		print(
			f"[live_refresh_loop] PREGAME_CADENCE_REWIND_FAILED error={type(exc).__name__}: {exc}",
			flush=True,
		)


def _record_pregame_sport_sweep_epochs(epoch: float, sports: list[str]) -> None:
	try:
		existing = _read_pregame_sport_sweep_epochs()
		for sport in sports:
			normalized = str(sport).strip().lower()
			existing[normalized] = float(epoch)
			# `#440` PHASE 1C: stamp the LEAGUES too, or a league-scoped sport can
			# never go quiet. Its own marker would be the only one ever written,
			# every league would read `no_marker`, and `_due_leagues_for_sport`'s
			# fail-open would make every league due on every tick -- the gate would
			# look enabled and do nothing. Computed from the SAME due-set the
			# filter used (both hit `_NEXT_FIXTURE_BY_LEAGUE_CACHE`), so the
			# leagues stamped are the leagues that actually swept.
			if normalized in _LEAGUE_SCOPED_SPORTS and _league_scoped_cadence_enabled():
				try:
					due, _ = _due_leagues_for_sport(
						normalized, now_epoch=float(epoch), markers=existing
					)
					for league in due:
						existing[_league_marker_key(normalized, league)] = float(epoch)
				except Exception as exc:
					print(
						f"[live_refresh_loop] PREGAME_LEAGUE_MARKER_SKIPPED sport={normalized} "
						f"error={type(exc).__name__}: {exc}",
						flush=True,
					)
		write_json_file(_pregame_sport_sweep_epochs_path(), existing)
	except Exception as exc:
		# A missing marker only ever fails open to an extra sweep.
		print(f"[live_refresh_loop] PREGAME_SWEEP_MARKER_WRITE_FAILED error={type(exc).__name__}: {exc}", flush=True)


# Last (launch_epoch, wrote) reported per sport (`#384`).
#
# `#378` printed on EVERY tick for every sport whose launch was older than 120s,
# so one stalled launch produced an unbounded stream of identical lines --
# measured 2026-08-12: 15 lines for a SINGLE 17:22 wnba launch, which reads as 15
# attempts and is how I mislabelled them in a watcher an hour later. The unit of
# this report is a LAUNCH, not a tick.
#
# In-process, deliberately: a reboot re-reporting once is useful (the state after
# a restart is worth stating), and persisting it would put diagnostic bookkeeping
# in the keyvalue store for no gain.
_ODDS_SWEEP_REPORTED: dict[str, tuple[float, bool]] = {}


def _odds_sweep_outcome_path() -> Path:
	return _meta_dir() / "last_odds_sweep_launch_by_sport.json"


def _record_odds_sweep_launch(epoch: float, sports: list[str]) -> None:
	"""Stamp when each sport's capture was LAUNCHED, for the next tick to judge."""
	try:
		payload = read_json_file(_odds_sweep_outcome_path())
		existing = dict(payload) if isinstance(payload, dict) else {}
		for sport in sports:
			key = str(sport).strip().lower()
			if key:
				existing[key] = float(epoch)
		write_json_file(_odds_sweep_outcome_path(), existing)
	except Exception as exc:  # noqa: BLE001 - a diagnostic must never break the tick
		print(f"[live_refresh_loop] ODDS_SWEEP_STAMP_FAILED error={type(exc).__name__}: {exc}", flush=True)


def _report_odds_sweep_outcomes(date_str: str) -> None:
	"""Did each launched sport's capture actually WRITE? (`#378`)

	THE LAUNCH IS FIRE-AND-FORGET AND ITS FAILURES ARE UNREADABLE. `launch_refresh_run`
	catches every exception into `meta["error"]`, which is written to a JSON file on
	the worker's own disk and never printed; the per-sport steps inside it log to a
	stderr file on that same disk. Neither reaches Render's collector, and
	refresh-worker serves no HTTP -- so from outside, a sport that swept and wrote
	nothing is indistinguishable from one that swept fine.

	Measured 2026-08-12: WNBA was KEPT by the pregame cadence filter at 11:08 and
	13:10 (the skip lines those ticks read `nfl,soccer` only), and MLB published its
	sidecar at 11:09:23 and 13:12:01 off the SAME launches -- while WNBA's last
	write stayed 07:18:51. So the board served 3 games and 848 rows priced off
	quotes 7.6 hours old, looking entirely healthy because every artifact
	downstream kept rebuilding on schedule.

	This is `#352`'s soccer-unit outcome check applied to odds capture, and for the
	same reason: the launch stamp says a sweep STARTED, only the artifact says it
	FINISHED. Compares the `book_quotes` sidecar mtime against the recorded launch
	epoch, one tick later, so the detached subprocess has had time to land.
	"""
	try:
		from syndicate.features.shared.odds_book_quotes import _state_path
	except Exception:
		return
	try:
		payload = read_json_file(_odds_sweep_outcome_path())
	except Exception:
		return
	if not isinstance(payload, dict) or not payload:
		return
	now = time.time()
	for sport, launched in sorted(payload.items()):
		try:
			launched_epoch = float(launched)
		except (TypeError, ValueError):
			continue
		if launched_epoch <= 0:
			continue
		since_launch = now - launched_epoch
		# Give the detached subprocess a tick to finish before judging it.
		if since_launch < 120:
			continue
		try:
			path = _state_path(str(sport), date_str)
			exists = path.is_file()
			mtime = path.stat().st_mtime if exists else 0.0
		except Exception as exc:  # noqa: BLE001
			print(
				f"[live_refresh_loop] ODDS_SWEEP_OUTCOME sport={sport} unknown=1 "
				f"error={type(exc).__name__}: {exc}",
				flush=True,
			)
			continue
		# 5s slack for clock skew between the launch stamp and the write.
		wrote = bool(exists and mtime >= launched_epoch - 5.0)
		# ONCE PER LAUNCH, PLUS ON CHANGE (`#384`). Reporting once only would be
		# wrong: the subprocess is DETACHED, so a launch judged at 120s can still
		# be running and land later -- a single early report would publish a
		# false wrote=False and never correct it. Reporting on transition keeps
		# steady state quiet while a False->True recovery still prints.
		previous = _ODDS_SWEEP_REPORTED.get(str(sport))
		if previous is not None and previous == (launched_epoch, wrote):
			continue
		_ODDS_SWEEP_REPORTED[str(sport)] = (launched_epoch, wrote)
		print(
			f"[live_refresh_loop] ODDS_SWEEP_OUTCOME sport={sport} wrote={wrote} "
			f"exists={exists} since_launch_s={int(since_launch)} "
			f"sidecar_age_s={int(now - mtime) if mtime else -1} path={path}",
			flush=True,
		)


def _apply_pregame_sport_cadence(
	sports: list[str],
	*,
	now_epoch: float,
	force_sports: set[str],
) -> tuple[list[str], list[str]]:
	"""(kept, skipped): drop sports mid-interval whose own games are not live.

	Per-SPORT, not per-phase, deliberately: the loop's phase is global, so
	before this filter a sport with no live game rode whatever cadence any
	OTHER sport's live window set -- WNBA re-swept every 60s for the whole of
	an MLB slate. A sport's own liveness is the only cadence signal that
	belongs to it.

	Fail-open rules, in order: an event-triggered sport (force_sports --
	lineup/injury change, join-mismatch resim) always sweeps; a sport whose
	liveness cannot be established sweeps; a sport with no checker sweeps; a
	sport with no marker sweeps. Only "definitively not live AND swept within
	its own interval" is dropped.
	"""
	date_str = central_today_iso()
	markers = _read_pregame_sport_sweep_epochs()
	kept: list[str] = []
	skipped: list[str] = []
	skip_detail: dict[str, tuple[float, float]] = {}
	for sport in sports:
		normalized = str(sport).strip().lower()
		if not normalized:
			continue
		if normalized in force_sports:
			kept.append(normalized)
			continue
		if normalized in _LEAGUE_SCOPED_SPORTS and _league_scoped_cadence_enabled():
			# `#440` PHASE 1C. Decided per LEAGUE, then collapsed back to a
			# sport-level keep/skip because that is what this function returns.
			#
			# The sport-level liveness checker still wins first and still
			# fails open: it reads the per-league live_state artifacts, which is
			# a stronger signal than a schedule clock, and a live match must
			# sweep regardless of any league's tier.
			checker = _LIVE_STATUS_CHECKERS.get(normalized)
			if checker is not None:
				try:
					if bool(checker(date_str)):
						kept.append(normalized)
						print(
							f"[live_refresh_loop] FIXTURE_CADENCE sport={normalized} scope=league decision=keep reason=sport_live",
							flush=True,
						)
						continue
				except Exception:
					kept.append(normalized)
					continue
			due, league_reasons = _due_leagues_for_sport(
				normalized, now_epoch=now_epoch, markers=markers
			)
			# EVERY league's reason, due or not. A league dropped silently is
			# indistinguishable from a league that stopped having fixtures --
			# and that ambiguity is what made `#341` take weeks to find.
			for league in sorted(league_reasons):
				print(
					f"[live_refresh_loop] FIXTURE_CADENCE sport={normalized} league={league} {league_reasons[league]}",
					flush=True,
				)
			if due:
				kept.append(normalized)
			else:
				skipped.append(normalized)
			print(
				f"[live_refresh_loop] FIXTURE_CADENCE sport={normalized} scope=league "
				f"due={','.join(due) if due else 'none'} of={len(league_reasons)}",
				flush=True,
			)
			continue
		interval = _pregame_sweep_interval_for_tick(normalized, now_epoch=now_epoch)
		if interval <= 0:
			kept.append(normalized)
			continue
		checker = _LIVE_STATUS_CHECKERS.get(normalized)
		if checker is None:
			kept.append(normalized)
			continue
		try:
			sport_live = bool(checker(date_str))
		except Exception:
			kept.append(normalized)
			continue
		if sport_live:
			kept.append(normalized)
			continue
		last_epoch = markers.get(normalized, 0.0)
		if last_epoch <= 0.0 or (now_epoch - last_epoch) >= interval:
			kept.append(normalized)
			continue
		skipped.append(normalized)
		skip_detail[normalized] = (now_epoch - last_epoch, float(interval))
	if skip_detail:
		# WHAT THE FILTER READ, not just what it decided (`#382`).
		#
		# `#378` established that WNBA never launches -- it produces no
		# ODDS_SWEEP_OUTCOME line at all, because a sport is only graded once it
		# has been stamped as launched. That ruled out "runs and writes nothing"
		# and left "is skipped", but not WHY.
		#
		# A sport reaches this branch only when 0 < (now - marker) < interval, so
		# the marker is the whole decision. WNBA's real capture last wrote at
		# 07:18:51Z -- 9h before this was added, against a 2h interval -- so its
		# marker must be advancing without a capture behind it.
		#
		# That is consistent by construction: markers are recorded BEFORE the
		# launch (`#25`, so a launch that dies costs one missed window rather
		# than a duplicate sweep). If the launch dies EVERY time, the marker
		# advances forever and the sport is skipped forever -- a permanent stall,
		# not the single missed window that rule anticipates. Printing the marker
		# age turns that from an inference into a reading.
		print(
			"[live_refresh_loop] PREGAME_CADENCE_DETAIL "
			+ " ".join(
				f"{sport}:marker_age_s={int(age)}/interval_s={int(iv)}"
				for sport, (age, iv) in sorted(skip_detail.items())
			),
			flush=True,
		)
	return kept, skipped


def _pregame_tick_follows_due_enabled() -> bool:
	"""On unless `SYNDICATE_PREGAME_TICK_FOLLOWS_DUE` is explicitly off. See below."""
	return _env_bool("SYNDICATE_PREGAME_TICK_FOLLOWS_DUE", default=True)


def _pregame_sports_due_in_seconds(*, now_epoch: float) -> dict[str, float]:
	"""Seconds until each sport's own pregame sweep is due (<= 0: due now).

	WHY THIS EXISTS (lane `layer2-freshness-1h`, 2026-10-02, user decision
	"1h last-polled freshness across all sports"). With nothing live the loop
	sleeps the IDLE interval (900s) after every tick, so a sport's per-sport
	interval was only CHECKED every ~16 min: any interval between 16 and 32 min
	fired at ~32. Measured on the fleet that evening: NFL/NCAAF set to 1800s
	ticked at 19:34, 19:50, 20:06Z and the board's oldest NFL/NCAAF/WNBA rows
	peaked at 59-60 min against a 60-min rule; a 1500s setting would have changed
	nothing. The idle wait and the off-hours gate now consult this.

	STRICT ON PURPOSE, unlike `_apply_pregame_sport_cadence`, which fails OPEN
	(no checker, unreadable liveness, no marker -> sweep). Fail-open there means
	"sweep anyway"; here it would mean "wake up and override the off-hours gate"
	on every tick -- a storm. So only a sport with a liveness checker that says
	NOT live, a stamped marker, and a positive interval is counted. League-scoped
	sports (soccer) decide per league and are left to the normal idle tick.
	"""
	try:
		configured = _live_refresh_loop_sports()
		tracked = (
			[item.strip().lower() for item in configured.split(",") if item.strip()]
			if configured
			else list(_LIVE_STATUS_CHECKERS.keys())
		)
	except Exception:
		return {}
	date_str = central_today_iso()
	markers = _read_pregame_sport_sweep_epochs()
	out: dict[str, float] = {}
	for sport in tracked:
		if sport in _LEAGUE_SCOPED_SPORTS:
			continue
		checker = _LIVE_STATUS_CHECKERS.get(sport)
		last_epoch = markers.get(sport, 0.0)
		if checker is None or last_epoch <= 0.0:
			continue
		try:
			if bool(checker(date_str)):
				continue
			interval = _pregame_sweep_interval_for_tick(sport, now_epoch=now_epoch)
		except Exception:
			continue
		if interval <= 0:
			continue
		out[sport] = (last_epoch + float(interval)) - float(now_epoch)
	return out


def _pregame_idle_wait_seconds(idle_seconds: int, *, now_epoch: float) -> int:
	"""The idle wait, cut short to wake when the next sport is due (+5s slack).

	Floored at 60s -- the live interval -- so a sport due "now" whose launch was
	refused cannot spin the loop.
	"""
	if not _pregame_tick_follows_due_enabled():
		return idle_seconds
	try:
		due = _pregame_sports_due_in_seconds(now_epoch=now_epoch)
	except Exception:
		return idle_seconds
	if not due:
		return idle_seconds
	soonest = min(due.values())
	return int(max(60, min(float(idle_seconds), soonest + 5.0)))


def _explicit_pregame_sweep_interval_seconds(sport: str) -> int | None:
	"""The operator's `SYNDICATE_PREGAME_SWEEP_INTERVAL_SECONDS_<SPORT>`, or None.

	Only the PER-SPORT key: the global fallback and the fixture-aware tiers are
	defaults, not a decision about this sport.
	"""
	raw = str(os.environ.get(f"SYNDICATE_PREGAME_SWEEP_INTERVAL_SECONDS_{str(sport).strip().upper()}") or "").strip()
	if not raw:
		return None
	try:
		value = int(raw)
	except (TypeError, ValueError):
		return None
	return value if value > 0 else None


def _pregame_relaunch_blocked(*, now_epoch: float, date_str: str, sports: Any = None) -> bool:
	"""True only when EVERY candidate sport is still inside its own cooldown.

	PER-SPORT SINCE 2026-08-14. THE COOLDOWN VALUE DID NOT CHANGE -- the
	COUPLING did, and the coupling was the defect.

	MEASURED CAUSE. This gate read ONE marker keyed by date alone, so a launch
	for ANY sport started the 1800s clock for EVERY sport, and it returned True
	for the whole tick before `_apply_pregame_sport_cadence` (which is already
	per-sport, and correct) ever ran. On refresh-worker 2026-08-14 that produced
	launch gaps of 30.0/30.5/39.5/30.5 min -- the cooldown, exactly -- with the
	sports ROTATING across launches, so MLB rode only every 2nd-4th one:

	    13:08:30 mlb | 14:40:00 nfl,wnba | 15:10:00 mlb,soccer
	    15:40:30 wnba | 16:20:00 mlb     | 16:50:30 nfl

	MLB's own capture cadence came out at 121.6 min (verified independently in
	the quote shard: bursts at 13:09:08, 15:10:44, 16:20:38, each ~20-40s after
	its launch). So the board served MLB prices up to two hours old, which is
	what put candidates on it that were no longer bettable.

	The retry-storm protection this gate exists for (2026-07-16, cold pregame
	pipelines relaunching before a 20-30 min attempt finished) is UNCHANGED:
	each sport still gets the full cooldown against its own last launch. What is
	removed is one sport's launch silencing the others.

	Fail-open, matching every other rule in this file: no sport list, an
	unreadable marker, or a different date all mean "not blocked" rather than a
	guessed block. A sport with no entry of its own inherits the legacy global
	`epoch`, so the first tick after this deploys behaves exactly as before
	instead of releasing every sport at once.
	"""
	cooldown = _pregame_relaunch_cooldown_seconds()
	if cooldown <= 0:
		return False
	last = _read_last_pregame_launch()
	last_date = str(last.get("date") or "")
	if last_date != date_str:
		return False
	try:
		legacy_epoch = float(last.get("epoch") or 0.0)
	except (TypeError, ValueError):
		legacy_epoch = 0.0
	candidates = [str(sport).strip().lower() for sport in (sports or []) if str(sport).strip()]
	if not candidates:
		# No candidate list resolved: fall back to the exact pre-2026-08-14
		# global behaviour rather than inventing a per-sport answer.
		return legacy_epoch > 0.0 and (now_epoch - legacy_epoch) < cooldown
	per_sport = last.get("sports") if isinstance(last.get("sports"), dict) else {}
	# Lane `slate-starting-soon-phase`: a starting-soon sport keeps a storm guard,
	# but a shorter one, so its T-10 closing sweep is not held off by a sweep
	# twenty minutes earlier. Flag off: every sport gets `cooldown`, as before.
	starting_soon_on = _slate_phase.starting_soon_enabled()
	for sport in candidates:
		try:
			sport_epoch = float(per_sport.get(sport) or 0.0)
		except (TypeError, ValueError):
			sport_epoch = 0.0
		if sport_epoch <= 0.0:
			sport_epoch = legacy_epoch
		sport_cooldown = cooldown
		# An EXPLICIT per-sport sweep interval shorter than the cooldown wins for
		# that sport (lane `layer2-freshness-1h`, 2026-10-02): NFL/NCAAF/WNBA set
		# to 1500s for the 1h freshness rule were otherwise held to this 1800s.
		# The operator chose that cadence for that sport; every sport left on
		# defaults keeps the full storm guard.
		explicit_interval = _explicit_pregame_sweep_interval_seconds(sport)
		if explicit_interval is not None:
			sport_cooldown = min(sport_cooldown, explicit_interval)
		if starting_soon_on and _slate_phase.current_phase(sport, now_epoch=now_epoch, date_str=date_str, need_live=False).phase == _slate_phase.PHASE_STARTING_SOON:
			sport_cooldown = min(cooldown, _slate_phase.starting_soon_relaunch_cooldown_seconds())
		if sport_epoch <= 0.0 or (now_epoch - sport_epoch) >= sport_cooldown:
			# One sport being due is enough to let the tick proceed. Which
			# sports actually launch is then decided by the per-sport filter
			# that already exists, not here.
			return False
	return True


def _hot_artifact_publish_watermark_path() -> Path:
	return _meta_dir() / "last_hot_artifact_publish_epoch.json"


def _hot_artifact_publish_since_epoch(*, tick_started_epoch: float) -> float:
	# Refreshes launch as detached (non-blocking) subprocesses that can take
	# several minutes to finish writing output -- almost always longer than
	# the launching tick's own brief synchronous execution. Using EACH tick's
	# own start time as the publish "since" cutoff (the previous behavior)
	# means a file's fixed mtime is compared against a monotonically
	# increasing sequence of cutoffs: too early for the launching tick (the
	# file doesn't exist yet) and, once any later tick's start time passes
	# the file's mtime, too late for every tick after that -- the file can
	# permanently never satisfy `mtime >= since_epoch_seconds` again.
	# Confirmed live: recommendations_2026-07-18.csv/game_cards_2026-07-18.csv
	# existed on the worker's disk from a clean, completed refresh run but
	# never reached the web service. A persisted watermark (floor = the end
	# of the last successful sweep) instead of each tick's own start time
	# fixes this: any file written since the last sweep gets caught by the
	# next one, regardless of how long the async refresh took or how many
	# tick intervals passed in between.
	payload = read_json_file(_hot_artifact_publish_watermark_path())
	try:
		stored = float(payload.get("epoch")) if isinstance(payload, dict) and payload.get("epoch") is not None else None
	except (TypeError, ValueError):
		stored = None
	if stored is None or stored <= 0.0:
		# No prior watermark (fresh deploy/backend): start tracking from now
		# rather than sweeping the full artifact history on the first tick.
		return tick_started_epoch
	return stored


def _record_hot_artifact_publish_watermark(epoch: float) -> None:
	write_json_file(_hot_artifact_publish_watermark_path(), {"epoch": epoch, "recordedAt": _utc_now()})


def _mlb_sim_tick_owner_here() -> bool:
	# Whether THIS service's tick should attempt to launch the MLB daily
	# sim / look-ahead / evening-next-day sim at all, vs. just observing
	# whether one is running (via the shared PID-verified pointer) to gate
	# its own odds-refresh launch. Defaults true so a service with no
	# explicit opinion keeps today's behavior; set false on any service
	# where sim-launch ownership has been relocated elsewhere (e.g.
	# live-odds-worker once refresh-worker owns it) to avoid two services
	# both attempting the same decision every tick -- harmless either way
	# since _launch_mlb_daily_sim's own decision functions and the shared
	# pointer prevent an actual double-launch, but wasteful and noisy.
	raw = str(os.environ.get("SYNDICATE_MLB_SIM_TICK_OWNER") or "").strip().lower()
	if not raw:
		return True
	return raw in ("1", "true", "yes", "y", "on")


def _mlb_refresh_tick_owner_here() -> bool:
	# Whether THIS service's tick should include "mlb" among the sports it
	# launches live-phase odds refreshes for, vs. leaving that entirely to
	# refresh-worker's own purpose-built MLB autorun
	# (_launch_autorun_mlb_refresh in run_refresh_worker.py, which reacts to
	# the live-lens report's actual staleness rather than a generic tick
	# interval). Both were confirmed independently deciding "MLB needs a
	# refresh" in the same window when both are enabled -- the cross-service
	# refresh-run lock (see _refresh_run_still_active in ops_refresh.py)
	# already makes that safe, but this removes the redundant decision-making
	# at the source instead of just tolerating the collision. Defaults true
	# so a service with no explicit opinion keeps today's behavior. Mirrors
	# _mlb_sim_tick_owner_here's existing pattern (2026-07-20 sim-ownership
	# move from live-odds-worker to refresh-worker).
	raw = str(os.environ.get("SYNDICATE_MLB_REFRESH_TICK_OWNER") or "").strip().lower()
	if not raw:
		return True
	return raw in ("1", "true", "yes", "y", "on")


# wncaab rides NCAAB's path (lane wncaab-module, 2026-11-02): swept on game days whatever SYNDICATE_ACTIVE_SPORTS lists.
_WEEKLY_SPORTS_TICK_EXCLUDABLE = ("nfl", "ncaaf", "ncaab", "wncaab")


def _weekly_sports_game_horizon_days() -> int:
	"""How far ahead a game counts as "the fast tick should own this sport".

	1 = today and tomorrow, matching the Layer 2 shortlist horizon. A football
	game kicking off tonight has had its market moving all day, so the day-of
	window alone would start capturing too late to be worth much.
	"""
	raw = str(os.environ.get("WEEKLY_SPORTS_GAME_HORIZON_DAYS") or "").strip()
	try:
		return max(0, int(raw or 1))
	except ValueError:
		return 1


def _weekly_sport_claimed_by_fast_tick(sport: str, date_str: str) -> bool:
	"""Does this weekly sport have games near enough to belong on the fast tick?

	Thin wrapper so both services name the same rule. `unknown_means_yes` is
	inherited deliberately: an unresolvable schedule must not silently demote a
	sport back to the 6-hourly path, because that failure is invisible -- it
	looks exactly like a quiet week.
	"""
	try:
		from syndicate.features.shared.schedule_adapter import sport_has_games_within

		return sport_has_games_within(sport, date_str, horizon_days=_weekly_sports_game_horizon_days())
	except Exception:
		return True


def _weekly_sports_refresh_tick_owner_here() -> bool:
	# Mirrors _mlb_refresh_tick_owner_here's pattern exactly, for the same
	# reason: without this split, this tick's own launch and refresh-worker's
	# weekly-sports autorun (_launch_autorun_weekly_sports_refresh in
	# run_refresh_worker.py) would both target the identical in-season
	# nfl/ncaaf/ncaab artifacts -- including at least one file that isn't even
	# date-partitioned -- the moment those sports are back in season. Unlike
	# MLB (where only a redundant decision was at stake, made safe by the
	# refresh-run lock), this is a REAL write race once football season
	# starts, not just wasted duplicate work. Defaults true so a service with
	# no explicit opinion keeps today's behavior.
	raw = str(os.environ.get("WEEKLY_SPORTS_REFRESH_TICK_OWNER") or "").strip().lower()
	if not raw:
		return True
	return raw in ("1", "true", "yes", "y", "on")


def _run_mlb_sim_tick() -> dict[str, Any]:
	"""Self-contained MLB sim/look-ahead/evening-sim decision+launch pass.

	Split out of _run_live_refresh_tick() so it can be called independently
	from a different service's loop (see scripts/run_refresh_worker.py) --
	the launch decisions (_mlb_daily_sim_enabled, _look_ahead_enabled,
	_mlb_evening_next_day_sim_enabled) already read their own env-var gates,
	so relocating ownership is just flipping those three flags between
	services, not new gating logic here. Computes its own now_epoch/date/
	any_live rather than accepting them as params so it's safe to call from
	any context.
	"""
	# THE WORKER'S MEMORY HEARTBEAT IS STARTED HERE, LAZILY AND IDEMPOTENTLY,
	# AND THIS IS A COMPROMISE THAT SHOULD BE READ AS ONE.
	#
	# The right hook is the worker's boot in `scripts/run_refresh_worker.py`.
	# That file is claimed by OPEN lane `live-inplay-board-cadence` in a
	# DIFFERENT session, and editing across lanes is exactly what the protocol
	# forbids, so it was not taken. This function is the only thing the worker
	# imports from a module this lane does hold, and the worker calls it every
	# non-drained cycle of its main loop -- so the FIRST such cycle after boot
	# starts the thread, and the thread then lives independently of every job,
	# which is the property that matters.
	#
	# WHAT THE COMPROMISE COSTS, stated rather than discovered later: if the
	# worker boots straight into a drain, or if this tick is ever gated off,
	# the heartbeat never starts and the blindness returns silently. Moving the
	# call to worker boot is the follow-up, and it needs that lane's owner.
	#
	# `start_standalone_memory_heartbeat` is idempotent and returns False when
	# already running or disabled, so calling it per tick costs a dict lookup.
	try:
		from syndicate.features.shared.memory_observability import (
			start_standalone_memory_heartbeat,
		)

		start_standalone_memory_heartbeat(label="refresh_worker")
	except Exception as exc:  # noqa: BLE001
		# Never let observability break the tick it is attached to.
		print(f"[live_refresh_loop] MEMORY_HEARTBEAT_START_FAILED {type(exc).__name__}: {exc}", flush=True)

	meta: dict[str, Any] = {}
	if not _mlb_sim_tick_owner_here():
		return meta

	# Independent of the three sim sub-features' early-return below -- this
	# doesn't need _any_tracked_sport_game_live() and should run on its own
	# cadence regardless of whether daily-sim/look-ahead/evening-sim are on.
	try:
		statcast_decision = _mlb_statcast_refresh_decision(now_epoch=datetime.now(timezone.utc).timestamp())
		if statcast_decision.get("launch"):
			meta["mlbStatcastRefresh"] = _launch_mlb_statcast_refresh()
		else:
			meta["mlbStatcastRefresh"] = {"launched": False, "reason": statcast_decision.get("reason")}
	except Exception as exc:
		meta["mlbStatcastRefresh"] = {"launched": False, "error": f"{type(exc).__name__}: {exc}"}

	if not (_mlb_daily_sim_enabled() or _look_ahead_enabled() or _mlb_evening_next_day_sim_enabled()):
		# None of the three sub-features are on -- skip _any_tracked_sport_game_live()
		# entirely rather than paying for its real per-sport live-status
		# subprocess checks for nothing.
		return meta
	tick_started_epoch = datetime.now(timezone.utc).timestamp()
	adaptive_enabled = _live_refresh_loop_adaptive_enabled()
	any_live = _any_tracked_sport_game_live() if adaptive_enabled else None
	selected_date = central_today_iso()

	# `#378`: judge the PREVIOUS tick's sweeps before starting this one. Reported
	# here rather than after the launch because the launch is detached -- checking
	# immediately would grade a subprocess that has not finished, which is how a
	# stall reads as a success.
	try:
		_report_odds_sweep_outcomes(selected_date)
	except Exception as exc:  # noqa: BLE001 - a diagnostic must never break the tick
		print(f"[live_refresh_loop] ODDS_SWEEP_OUTCOME_FAILED error={type(exc).__name__}: {exc}", flush=True)

	# MLB daily sim is dispatched independently of the odds-refresh call
	# below: its cadence/gate differs from NBA/WNBA's, and the vendor
	# script's own PID lock (not ops_refresh's single-active-refresh
	# assertion) is the correct concurrency guard for it. The launched
	# wrapper publishes its own results synchronously on completion (see
	# run_mlb_daily_sim_job.py), so the tick's publish sweep doesn't need to
	# account for it.
	try:
		mlb_decision = _mlb_daily_sim_decision(now_epoch=tick_started_epoch, date_str=selected_date)
		if mlb_decision.get("force"):
			meta["mlbDailySim"] = _launch_mlb_daily_sim(selected_date, mlb_decision)
		else:
			meta["mlbDailySim"] = {"launched": False, "reason": mlb_decision.get("reason")}
	except Exception as exc:
		meta["mlbDailySim"] = {"launched": False, "error": f"{type(exc).__name__}: {exc}"}

	# Look-ahead: while idle, proactively warm tomorrow's slate instead of
	# only reacting once central_today_iso() rolls over. Independent of the
	# day's own odds-refresh launch -- a collision with it is handled by
	# launch_refresh_run's existing single-active-refresh guard.
	try:
		look_ahead_decision = _look_ahead_decision(now_epoch=tick_started_epoch, selected_date=selected_date, any_live=any_live)
		if look_ahead_decision.get("launch"):
			meta["lookAhead"] = _launch_look_ahead_refresh(look_ahead_decision)
			_look_ahead_rewind_after_lane_busy(
				meta["lookAhead"], look_ahead_decision, now_epoch=tick_started_epoch, record=_record_look_ahead_check
			)
		else:
			meta["lookAhead"] = {"ok": False, "launched": False, "reason": look_ahead_decision.get("reason")}
	except Exception as exc:
		meta["lookAhead"] = {"ok": False, "launched": False, "error": f"{type(exc).__name__}: {exc}"}

	# Second day of the look-ahead window (selected_date + 2). Skipped
	# whenever day 1 just launched this same tick -- don't stack two heavy
	# refresh launches back to back on Render's tight memory headroom; the
	# next idle tick picks day 2 up instead.
	if meta.get("lookAhead", {}).get("launched"):
		meta["lookAheadDay2"] = {"ok": True, "launched": False, "reason": "day1_launched_this_tick"}
	else:
		try:
			look_ahead_day2_decision = _look_ahead_decision_day2(now_epoch=tick_started_epoch, selected_date=selected_date, any_live=any_live)
			if look_ahead_day2_decision.get("launch"):
				meta["lookAheadDay2"] = _launch_look_ahead_refresh(look_ahead_day2_decision)
				_look_ahead_rewind_after_lane_busy(
					meta["lookAheadDay2"],
					look_ahead_day2_decision,
					now_epoch=tick_started_epoch,
					record=_record_look_ahead_check_day2,
				)
			else:
				meta["lookAheadDay2"] = {"ok": False, "launched": False, "reason": look_ahead_day2_decision.get("reason")}
		except Exception as exc:
			meta["lookAheadDay2"] = {"ok": False, "launched": False, "error": f"{type(exc).__name__}: {exc}"}

	try:
		evening_sim_decision = _mlb_evening_next_day_sim_decision(now_epoch=tick_started_epoch, selected_date=selected_date)
		if evening_sim_decision.get("force"):
			meta["mlbEveningNextDaySim"] = _launch_mlb_daily_sim(str(evening_sim_decision.get("date")), evening_sim_decision)
		else:
			meta["mlbEveningNextDaySim"] = {"launched": False, "reason": evening_sim_decision.get("reason")}
	except Exception as exc:
		meta["mlbEveningNextDaySim"] = {"launched": False, "error": f"{type(exc).__name__}: {exc}"}

	return meta


def _slate_phases_for_tick(*, now_epoch: float, date_str: str) -> dict[str, Any]:
	"""Every in-season sport's slate phase, for the tick meta. Lane `slate-starting-soon-phase`.

	Only while observing (`SYNDICATE_SLATE_PHASE_OBSERVE`, or the starting-soon
	flag itself): resolving phases costs schedule fetches and ESPN liveness
	subprocesses, so with both flags absent the tick does nothing new. Printed on
	each transition (`SLATE_PHASE`) so the phase is readable on production before
	anything acts on it. Scoped to `_active_sports_for_date` so an off-season
	sport costs no liveness subprocess. Never raises -- this runs on every tick.
	"""
	if not _slate_phase.observe_enabled():
		return {"enabled": False, "observing": False}
	try:
		sports = [item.strip().lower() for item in str(_active_sports_for_date(date_str) or "").split(",") if item.strip()]
		phases = _slate_phase.resolve_phases(sports, now_epoch=now_epoch, date_str=date_str)
		_slate_phase.print_transitions(phases, prefix="[live_refresh_loop]")
		# For the web board (`/api/intelligence/slate-phases`). Its own shared-state
		# file, written only while observing -- see `slate_phase.publish_phases`.
		_slate_phase.publish_phases(phases, now_epoch=now_epoch, write=write_json_file)
		return {
			"enabled": _slate_phase.starting_soon_enabled(),
			"observing": True,
			"sports": {sport: phase.as_meta() for sport, phase in phases.items()},
		}
	except Exception as exc:
		return {"enabled": _slate_phase.starting_soon_enabled(), "error": f"{type(exc).__name__}: {exc}"}


def _drop_t_windows_covered_by_recent_sweep(
	t_window_sports: set[str],
	t_window_due: dict[str, dict[str, float]],
	*,
	now_epoch: float,
	date_str: str,
) -> set[str]:
	"""Credit a due window to a sweep that ran within the min gap instead of
	forcing another. Bounds a many-game slate (NCAAB's staggered tips, NFL's 13
	games at 12:00) to one forced sweep per gap rather than one per game."""
	try:
		sweep_epochs = _read_pregame_sport_sweep_epochs()
	except Exception:
		return t_window_sports
	covered = {
		sport
		for sport in t_window_sports
		if not _slate_phase.t_window_force_allowed(sweep_epochs.get(sport), now_epoch=now_epoch)
	}
	if covered:
		print(
			f"[live_refresh_loop] T_WINDOW_COVERED_BY_RECENT_SWEEP sports={','.join(sorted(covered))} "
			f"min_gap_s={_slate_phase.t_window_min_gap_seconds()}",
			flush=True,
		)
		for sport in covered:
			_record_t_window_markers(date_str, t_window_due[sport])
	return t_window_sports - covered


def _nfl_injuries_file_for_date(date_str: str) -> Path | None:
	"""The nflverse injury CSV `fetch_nfl_injuries.py` writes (season = the
	calendar year, the same rule the fetch autorun uses)."""
	try:
		from syndicate.features.nfl.sources import nfl_injuries_path

		return nfl_injuries_path(int(str(date_str)[:4]))
	except Exception:
		return None


#: Sports whose injury FILE, when it changes while the slate starts soon,
#: forces a sweep. NBA/WNBA are not here: `_should_force_sim_rerun` already
#: fingerprints their lineups/injuries every tick inside the tip-off window.
def _nfl_game_injuries_file_for_date(date_str: str) -> Path | None:
	"""ESPN game-day statuses (`scripts/fetch_nfl_game_injuries.py`, lane
	`nfl-game-day-injuries`). Timestamp-free, so it changes only when a status does."""
	try:
		from syndicate.features.nfl.game_injuries import statuses_path

		return statuses_path(date_str)
	except Exception:
		return None


#: Sport -> resolvers of injury files whose change forces a sweep. A value may be
#: one resolver or a tuple; each file is fingerprinted separately. NFL watches
#: the nflverse practice-report CSV AND the game-day ESPN statuses.
_STARTING_SOON_INJURY_FILES = {"nfl": (_nfl_injuries_file_for_date, _nfl_game_injuries_file_for_date)}


def _starting_soon_injury_change_sports(sports: Iterable[str], *, now_epoch: float, date_str: str) -> set[str]:
	"""Starting-soon sports whose injury file changed since the last tick.

	Forces an ODDS sweep, not a resim: NFL's sim applies no injury adjustment
	(`generate_smartsim2_nfl_projections.py`, off after its backtest), so a
	resim would reproduce the same numbers. What an inactive DOES move is the
	market -- props above all -- and a full sweep is what captures that.
	"""
	if not _slate_phase.starting_soon_enabled():
		return set()
	changed: set[str] = set()
	for sport in sports:
		normalized = str(sport or "").strip().lower()
		resolvers = _STARTING_SOON_INJURY_FILES.get(normalized)
		if resolvers is None:
			continue
		if callable(resolvers):
			resolvers = (resolvers,)
		try:
			if _slate_phase.current_phase(normalized, now_epoch=now_epoch, date_str=date_str, need_live=False).phase != _slate_phase.PHASE_STARTING_SOON:
				continue
			for index, resolver in enumerate(resolvers):
				path = resolver(date_str)
				if path is None:
					continue
				# First file keeps the bare sport key so its stored baseline survives.
				state_key = normalized if index == 0 else f"{normalized}:{index}"
				if _slate_phase.injury_file_changed(
					state_key,
					path,
					read_state=read_json_file,
					write_state=write_json_file,
					state_path=_meta_dir() / "starting_soon_injury_fingerprints.json",
					date_str=date_str,
				):
					changed.add(normalized)
		except Exception as exc:
			print(f"[live_refresh_loop] STARTING_SOON_INJURY_CHECK_FAILED sport={normalized} {type(exc).__name__}: {exc}", flush=True)
	if changed:
		print(f"[live_refresh_loop] STARTING_SOON_INJURY_CHANGE_SWEEP sports={','.join(sorted(changed))}", flush=True)
	return changed


def _run_live_refresh_tick() -> dict[str, Any]:
	tick_started_epoch = datetime.now(timezone.utc).timestamp()
	adaptive_enabled = _live_refresh_loop_adaptive_enabled()
	any_live = _any_tracked_sport_game_live() if adaptive_enabled else None
	effective_phase = ("live" if any_live else "pregame") if adaptive_enabled else _live_refresh_loop_phase()
	selected_date = central_today_iso()
	force_sim_rerun = _should_force_sim_rerun(now_epoch=tick_started_epoch, date_str=selected_date)
	# An NBA-only lineup/injury change was forcing WNBA's refresh script to
	# bypass its cache too (and vice versa), since force_refresh applied to
	# the whole combined launch rather than just the sport that changed.
	# Falls back to forcing both when the changed-sport detail isn't
	# available (e.g. a test mocks _should_force_sim_rerun directly) --
	# same behavior as before this fix, just not narrowed.
	force_refresh_sports = (
		",".join(sorted(_last_lineup_injury_changed_sports())) if force_sim_rerun else None
	) or (",".join(sorted(_LINEUP_INJURY_FETCH_PACKAGES)) if force_sim_rerun else None)
	# Soccer's join-mismatch resim. Deliberately expressed as "add soccer to
	# the sports whose refresh bypasses its cache" rather than as a new
	# subprocess launcher like _launch_mlb_daily_sim: soccer's sim rebuild is
	# ALREADY a step inside the odds refresh (build_soccer_artifacts.py, via
	# refresh_odds_sources.py's "Refresh {league}'s current-week simulation,
	# props, and recommendation artifacts"), so forcing that refresh is
	# sufficient to resim, and reusing this proven path avoids adding a
	# second set of active pointers, status files, timeouts and backoff on a
	# worker that has already been OOM-killed twice this month.
	soccer_resim_leagues = _soccer_join_mismatch_leagues(now_epoch=tick_started_epoch, date_str=selected_date)
	if soccer_resim_leagues:
		force_sim_rerun = True
		existing_sports = [piece for piece in str(force_refresh_sports or "").split(",") if piece]
		force_refresh_sports = ",".join(sorted(set(existing_sports) | {"soccer"}))
		print(
			f"[live_refresh_loop] SOCCER_JOIN_MISMATCH_RESIM_TRIGGERED date={selected_date} "
			f"leagues={','.join(soccer_resim_leagues)}",
			flush=True,
		)
	effective_mode = "full" if force_sim_rerun else _live_refresh_loop_mode()
	meta = {
		"startedAt": _utc_now(),
		"date": selected_date,
		"phase": effective_phase,
		"adaptive": adaptive_enabled,
		"anyLive": bool(any_live) if adaptive_enabled else None,
		"regions": _live_refresh_loop_regions(),
		"executionMode": _live_refresh_loop_execution_mode(),
		"mode": effective_mode,
		"simRerunTriggered": force_sim_rerun,
		"skipMirror": bool(_live_refresh_loop_skip_mirror()),
		"sports": _live_refresh_loop_sports() or "active",
	}

	meta["slatePhases"] = _slate_phases_for_tick(now_epoch=tick_started_epoch, date_str=selected_date)
	meta.update(_run_mlb_sim_tick())
	weather_launch = _maybe_launch_weather_fetch(now_epoch=tick_started_epoch, date_str=selected_date)
	if weather_launch is not None:
		meta["weatherFetch"] = weather_launch
	sim_process_running = _mlb_daily_sim_process_still_running()
	memory_headroom_snapshot = _odds_refresh_memory_headroom_snapshot() if sim_process_running else None
	if memory_headroom_snapshot is not None:
		meta["oddsRefreshMemoryHeadroom"] = memory_headroom_snapshot
		print(f"[live_refresh_loop] ODDS_REFRESH_MEMORY_HEADROOM_CHECK {json.dumps(memory_headroom_snapshot, sort_keys=True)}", flush=True)
	memory_headroom_sufficient = bool(memory_headroom_snapshot and memory_headroom_snapshot["sufficient"])
	sim_blocks_refresh = sim_process_running and not (
		(_odds_refresh_starvation_override_enabled() and _odds_refresh_starved(now_epoch=tick_started_epoch))
		or memory_headroom_sufficient
	)
	# Mirror of the mlbDailySim gate above (is_refresh_run_active): that gate
	# only stops a NEW sim from launching on top of an in-flight odds refresh,
	# but does nothing once a sim IS running -- the live-phase tick still
	# fired every ~60s regardless, relaunching the full odds-refresh pipeline
	# (which can itself spike WNBA to 1.3-1.5GB RSS) on top of the resident
	# sim process tree for its whole ~45-55min run. Confirmed via production
	# ALL_PROCESS_MEMORY snapshots: container hit 2048/2048MB (100%) with both
	# pipelines resident at once. Skipping here is symmetric with the existing
	# one-directional gate and equally conservative -- a delayed odds tick is
	# cheap, a container OOM-kill is not.
	#
	# Two independent, opt-outable exceptions can let the FULL combined refresh
	# proceed anyway: _odds_refresh_starved() (a blind elapsed-time ceiling,
	# disabled by default -- reverted 2026-07-18 after it forced refreshes into
	# an actually-resident sim and OOMed regardless of wait length) and
	# _odds_refresh_memory_headroom_snapshot() (measures REAL cgroup headroom
	# right now; a --only-game-pks-scoped sim CAN have a much smaller
	# footprint than the old whole-slate one, but proving it from measured
	# memory beats guessing from scope or elapsed time).
	#
	# 2026-07-19: neither exception fired reliably on a genuinely busy 16-game
	# slate (headroom hovered 900MB-1550MB, never the required 1800MB), so the
	# mutex deferred EVERY live-phase tick for 3+ hours straight -- even
	# sports whose refresh leg poses none of the OOM risk the mutex exists to
	# prevent. Only WNBA's refresh leg has ever been measured causing that
	# spike, so when the mutex would otherwise block the whole tick, launch
	# every other configured sport anyway and defer only WNBA specifically.
	skip_launch = False
	launch_sports = _live_refresh_loop_sports()
	mlb_owned_elsewhere = not _mlb_refresh_tick_owner_here()
	weekly_sports_owned_elsewhere = not _weekly_sports_refresh_tick_owner_here()
	if launch_sports is None and (mlb_owned_elsewhere or weekly_sports_owned_elsewhere):
		# No explicit sports override configured -- launch_refresh_run would
		# otherwise resolve the full active-season set itself (including
		# "mlb" and/or nfl/ncaaf/ncaab), duplicating refresh-worker's own
		# purpose-built autoruns for whichever of those it owns.
		excluded_sports = set()
		if mlb_owned_elsewhere:
			excluded_sports.add("mlb")
		if weekly_sports_owned_elsewhere:
			# ...except on days they actually have games. Measured 2026-08-07:
			# blanket-excluding these left the NFL board 24 HOURS between
			# captures (age_seconds ~86,455) against MLB's ~26 minutes, because
			# the weekly autorun they were handed to runs 6-hourly and is
			# default-OFF. Prices move continuously whether or not games are
			# weekly, so a board built to show best-price-across-books cannot
			# refresh a few times a day.
			#
			# The write race the split exists to prevent still cannot happen:
			# refresh-worker's _active_weekly_sports_for_date drops exactly the
			# sports this keeps, using the SAME predicate, so ownership is
			# partitioned rather than shared. Do not reimplement the rule on
			# either side.
			excluded_sports.update(
				sport
				for sport in _WEEKLY_SPORTS_TICK_EXCLUDABLE
				if not _weekly_sport_claimed_by_fast_tick(sport, selected_date)
			)
		launch_sports = ",".join(sport for sport in _live_refresh_loop_effective_sports(selected_date) if sport not in excluded_sports)
	wnba_forced_through = False
	if sim_blocks_refresh:
		effective_sports = _live_refresh_loop_effective_sports(selected_date)
		if "wnba" in effective_sports:
			wnba_skip_seconds = _wnba_odds_refresh_skip_seconds(now_epoch=tick_started_epoch)
			wnba_starved = _wnba_odds_refresh_starved(now_epoch=tick_started_epoch)
			meta["oddsRefreshWnbaSkipped"] = {
				"reason": "mlb_daily_sim_still_running",
				"headroom": memory_headroom_snapshot,
				"skippedForSeconds": wnba_skip_seconds,
				"starvationOverrideEnabled": _wnba_odds_refresh_starvation_override_enabled(),
				"forcedThrough": wnba_starved,
			}
			if wnba_starved:
				# Opt-in only (see _wnba_odds_refresh_starvation_override_enabled) --
				# accepting the same OOM risk the whole-tick override was reverted
				# for, deliberately, because this only fires after WNBA has been
				# skipped for _wnba_odds_refresh_starvation_ceiling_seconds()
				# straight, not on every resident-sim tick.
				print(f"[live_refresh_loop] WNBA_ODDS_REFRESH_FORCED_THROUGH skipped_for_seconds={wnba_skip_seconds}", flush=True)
				wnba_forced_through = True
		sports_to_launch = [
			sport
			for sport in effective_sports
			if (sport != "wnba" or wnba_forced_through)
			and (sport != "mlb" or _mlb_refresh_tick_owner_here())
			and (
				sport not in _WEEKLY_SPORTS_TICK_EXCLUDABLE
				or _weekly_sports_refresh_tick_owner_here()
				or _weekly_sport_claimed_by_fast_tick(sport, selected_date)
			)
		]
		if sports_to_launch:
			launch_sports = ",".join(sports_to_launch)
		else:
			meta["ok"] = False
			meta["skipped"] = True
			meta["error"] = "odds refresh deferred: MLB daily sim is still running (avoid stacking two heavy pipelines in the same container)"
			skip_launch = True
	# Resolved the same way the cadence filter below resolves it, so the gate
	# and the filter judge the SAME set. Falls back to None on any problem,
	# which `_pregame_relaunch_blocked` treats as the old global behaviour.
	try:
		_cooldown_candidate_sports = (
			[piece for piece in str(launch_sports).split(",") if piece]
			if launch_sports
			else list(_live_refresh_loop_effective_sports(selected_date))
		)
	except Exception:
		_cooldown_candidate_sports = None
	if not skip_launch and effective_phase == "pregame" and _pregame_relaunch_blocked(
		now_epoch=tick_started_epoch, date_str=selected_date, sports=_cooldown_candidate_sports
	):
		meta["ok"] = False
		meta["skipped"] = True
		meta["error"] = "pregame refresh relaunch blocked by cooldown (previous attempt still within cooldown window)"
		# #107. Unlike the off-hours gate two blocks down (which prints
		# ODDS_REFRESH_OFF_HOURS_SKIPPED every time it fires), this cooldown
		# had no log line at all -- only meta["error"], readable solely by
		# catching the exact tick that hit it via /api/ops/live-refresh/state
		# before the next tick overwrites it. Confirmed live 2026-07-28: this
		# made the cooldown's actual observed cadence impossible to verify
		# from logs, the reason #107 stayed open. Printing it closes that gap
		# the same way the off-hours gate already does.
		print(
			f"[live_refresh_loop] PREGAME_RELAUNCH_COOLDOWN_SKIPPED cooldown_s={_pregame_relaunch_cooldown_seconds()}",
			flush=True,
		)
		skip_launch = True
	if not skip_launch and _off_hours_gate_blocks_launch(now_epoch=tick_started_epoch, any_live=any_live, date_str=selected_date):
		# #15 off-hours gate. When NOTHING is live, every sweep prices a
		# board nobody's odds are moving for. The idle interval (900s) and
		# pregame cooldown (1800s) already throttled off-hours to ~2
		# sweeps/hour; this halves that again by default and makes the
		# ceiling explicit and tunable rather than an accident of two
		# unrelated settings. Fail-open by construction: adaptive off or an
		# unreadable liveness signal means any_live is None, not False, and
		# the gate only ever fires on a definite False -- an odds refresh
		# that cannot establish liveness must sweep, not starve.
		#
		# #15 follow-up (2026-08-04): the ceiling is tiered -- shorter while
		# a tracked sport still has a game ahead of us today, since real
		# pregame line movement only happens in that window and a flat
		# 3600s blackout was capping an entire slate's pregame capture to
		# one or two data points regardless of how many hours were left
		# before the next game. Recomputed here (not read back from the
		# gate call above) purely for this diagnostic message.
		game_day = _any_tracked_sport_has_upcoming_game(selected_date, now_epoch=tick_started_epoch)
		active_ceiling = _off_hours_game_day_max_staleness_seconds() if game_day else _off_hours_max_staleness_seconds()
		meta["ok"] = False
		meta["skipped"] = True
		meta["offHoursSkipped"] = True
		meta["offHoursGameDay"] = game_day
		meta["error"] = "off-hours: no tracked game live; next sweep when the staleness ceiling expires or a game goes live"
		print(
			f"[live_refresh_loop] ODDS_REFRESH_OFF_HOURS_SKIPPED game_day={game_day} active_ceiling_s={active_ceiling} "
			f"dead_period_ceiling_s={_off_hours_max_staleness_seconds()} game_day_ceiling_s={_off_hours_game_day_max_staleness_seconds()}",
			flush=True,
		)
		skip_launch = True
	if not skip_launch:
		# #15 Phase 1: per-sport pregame cadence. A sport whose OWN games are
		# not live doesn't need the tick cadence -- its lines drift, they
		# don't move -- and before this filter every non-live sport rode
		# whatever cadence the loop was on, including MLB's 60s LIVE cadence
		# for the whole of a 14h slate. Each sport now sweeps pregame at most
		# once per its configured interval (default 2h; soccer 8h, i.e. the
		# 2-3/day a weekly sport's drift actually shows), full cadence
		# resuming the moment that sport itself is live.
		#
		# Deliberately full sweeps, not lines-only: the 2h drift points are
		# also the midday PROP samples the movement/CLV surfaces need
		# (decided 2026-07-27). Market tiering is Phase 2; per-game
		# T-75/T-10 ramp-and-close capture is Phase 3 and outranks it.
		#
		# Event triggers bypass the interval by design: a lineup or injury
		# change IS the movement worth sampling, so force_refresh_sports
		# sweeps regardless of how recent the last drift point was.
		try:
			resolved_launch_sports = (
				[piece for piece in str(launch_sports).split(",") if piece]
				if launch_sports
				else list(_live_refresh_loop_effective_sports(selected_date))
			)
			force_sports = {piece for piece in str(force_refresh_sports or "").split(",") if piece}
			# #82 Phase 3. T-window sweeps bypass the cadence filter the same
			# way lineup changes do: an imminent start IS the reason to sweep.
			# Markers are recorded before the launch (the #25 fail-closed
			# rule: a launch that dies costs one missed window, never a
			# duplicate storm), and only for sports actually in this launch --
			# a sport excluded by owner rules keeps its window armed for the
			# service that owns it.
			t_window_due = _t_window_due_sports(now_epoch=tick_started_epoch, date_str=selected_date)
			t_window_sports = {sport for sport in t_window_due if sport in resolved_launch_sports}
			if t_window_sports and _slate_phase.starting_soon_enabled():
				t_window_sports = _drop_t_windows_covered_by_recent_sweep(
					t_window_sports, t_window_due, now_epoch=tick_started_epoch, date_str=selected_date
				)
			injury_sports = _starting_soon_injury_change_sports(
				resolved_launch_sports, now_epoch=tick_started_epoch, date_str=selected_date
			)
			if injury_sports:
				meta["startingSoonInjurySweeps"] = sorted(injury_sports)
				force_sports |= injury_sports
			if t_window_sports:
				meta["tWindowSweeps"] = {sport: sorted(t_window_due[sport]) for sport in t_window_sports}
				print(
					f"[live_refresh_loop] T_WINDOW_SWEEP_DUE {json.dumps(meta['tWindowSweeps'], sort_keys=True)}",
					flush=True,
				)
				for sport in t_window_sports:
					_record_t_window_markers(selected_date, t_window_due[sport])
				force_sports |= t_window_sports
			kept_sports, cadence_skipped = _apply_pregame_sport_cadence(
				resolved_launch_sports,
				now_epoch=tick_started_epoch,
				force_sports=force_sports,
			)
			if cadence_skipped:
				meta["pregameCadenceSkipped"] = cadence_skipped
				print(
					f"[live_refresh_loop] PREGAME_CADENCE_SKIPPED sports={','.join(sorted(cadence_skipped))}",
					flush=True,
				)
				if not kept_sports:
					meta["ok"] = False
					meta["skipped"] = True
					meta["error"] = "pregame cadence: every sport swept within its own interval; nothing due"
					skip_launch = True
				else:
					launch_sports = ",".join(kept_sports)
			# Nothing dropped: leave launch_sports EXACTLY as it was --
			# None means launch_refresh_run resolves the active set itself,
			# and that contract must survive this filter untouched.
		except Exception as exc:
			# The filter must never be the reason odds stop refreshing --
			# fail open to the unfiltered launch.
			print(f"[live_refresh_loop] PREGAME_CADENCE_FILTER_FAILED error={type(exc).__name__}: {exc}", flush=True)
	if not skip_launch:
		if effective_phase == "pregame":
			# Stamp ONLY the sports in THIS launch. `launch_sports` is the
			# post-filter set by this point; None still means "resolve the
			# active set", so resolve it the same way rather than stamping
			# nothing and leaving every sport permanently due -- which would
			# turn the cooldown off entirely instead of making it per-sport.
			try:
				_launched_sports = (
					[piece for piece in str(launch_sports).split(",") if piece]
					if launch_sports
					else list(_live_refresh_loop_effective_sports(selected_date))
				)
			except Exception:
				_launched_sports = None
			_record_pregame_launch(tick_started_epoch, selected_date, _launched_sports)
		# Fail-closed (#25): record the ATTEMPT before launching, not the
		# success after. These markers are what the interval gates read to
		# decide "did we already refresh recently", and they used to be
		# written inside the try below, after launch_refresh_run returned.
		#
		# launch_refresh_run spawns a detached subprocess and then does more
		# work (state writes, manifest bookkeeping). If it raises AFTER the
		# spawn -- or the container is killed in that window -- the sweep is
		# genuinely running but no marker exists, so the next tick sees "no
		# recent launch" and starts a SECOND one. That is two concurrent
		# OddsAPI sweeps (#20) burning credits against a budget already over
		# target, and it is the same shape as the look-ahead firing at ~28min
		# instead of 60 (#24).
		#
		# Recording first inverts the failure: a launch that dies costs one
		# skipped interval instead of a duplicate sweep. A missed refresh is
		# self-correcting on the next tick; a duplicate is not -- it burns
		# credits and can stack two heavy pipelines in a 2GB container.
		# _record_pregame_launch above already had it right.
		# Captured so a launch that NEVER STARTED can put it back. This marker is
		# read as "when did odds last refresh" by `_off_hours_gate_blocks_launch`
		# (which BLOCKS a launch while `now - epoch < ceiling`) and by
		# `_odds_refresh_starved`. A refusal that advances it therefore
		# suppresses REAL launches for up to the ceiling on the strength of a
		# refresh that did not happen -- the same record-first defect the
		# per-sport pregame epochs had, on the global marker.
		_global_launch_prior = _read_last_odds_refresh_launch()
		# Bound HERE, beside the capture, so both share the same fate on the
		# skip_launch path: unbound -> NameError -> the rewind block below
		# treats it as "nothing was ever stamped, nothing to undo".
		_launch_refused_before_start = False
		_record_odds_refresh_launch(tick_started_epoch)
		try:
			# launch_sports is None when unconfigured (launch_refresh_run then
			# resolves the full season-active-for-date set itself) -- resolve
			# the same way here rather than assuming an unset launch_sports
			# means WNBA wasn't included.
			launched_sports = launch_sports.split(",") if launch_sports else _live_refresh_loop_effective_sports(selected_date)
			if "wnba" in launched_sports:
				_record_wnba_odds_refresh_launch(tick_started_epoch)
			# #15 Phase 1: per-sport sweep markers, recorded for every sport
			# in the launch (live included -- the filter only consults a
			# marker when the sport is NOT live, and a marker refreshed
			# during live play just means the first post-slate pregame sweep
			# waits one interval, with the slate-end data still fresh).
			# Captured BEFORE the stamp so a launch that produces no run can be
			# rewound -- see `_rewind_pregame_sport_sweep_epochs`. Read here
			# rather than inside the stamp so the two see the same file state.
			_pregame_marker_prior = _read_pregame_sport_sweep_epochs()
			_pregame_marker_sports = list(launched_sports)
			_record_pregame_sport_sweep_epochs(tick_started_epoch, list(launched_sports))
			_record_odds_sweep_launch(tick_started_epoch, list(launched_sports))
			# THE EVENT LINE. Every other launch-side print in this file is a
			# `*_FAILED` variant, so a launch that SUCCEEDED was invisible and
			# only its side effects could be observed.
			#
			# Measured 2026-08-18: after the sweep-ownership gate shipped,
			# answering "did live-odds-worker actually take the sweep over?"
			# required reconstructing the launch time from two
			# `PREGAME_CADENCE_DETAIL` marker ages (884s @ 00:10:24 and 950s @
			# 00:11:29, both resolving to a 23:55:40Z stamp). That arithmetic
			# should not be the only way to see a launch -- and reading the
			# ABSENCE of `ODDS_SWEEP_OUTCOME` instead produced a WRONG conclusion
			# first, because that line GRADES a prior launch and lags it, so it
			# can never answer "did one start just now".
			#
			# Printed AFTER the markers are recorded, so it means "launched and
			# stamped" rather than "about to try" -- a line that fires before the
			# thing it reports would be the same false-signal problem in a new
			# place.
			print(
				f"[live_refresh_loop] ODDS_SWEEP_LAUNCHED date={selected_date} "
				f"sports={','.join(launched_sports) or '<none>'} "
				f"count={len(launched_sports)} epoch={int(tick_started_epoch)}",
				flush=True,
			)
		except Exception as exc:
			# Resolving the sport list must never be the reason a refresh
			# doesn't launch; the WNBA marker is only a gate input.
			print(f"[live_refresh_loop] WNBA_LAUNCH_MARKER_SKIPPED error={type(exc).__name__}: {exc}", flush=True)
		try:
			wnba_only_matchups_arg = _wnba_only_matchups_arg_from_changed(_last_wnba_lineup_injury_changed_matchups())
			# `#440` Phase 1c: scope the soccer half of this launch to the leagues
			# whose own fixture clock says they are due.
			#
			# PASSED AS **kwargs AND OMITTED ENTIRELY WHEN None, rather than passed
			# as `soccer_leagues=None`. With 1c off `_due_league_scope_text` always
			# returns None, and omitting it makes this call BYTE-IDENTICAL to its
			# pre-1c form -- which is what a dark-launched change is supposed to
			# be. Passing the key unconditionally broke six `test_run_tick_*`
			# assertions that pin the exact launch kwargs; those tests were right
			# and the call was wrong. None is also the uncertain path (flag off,
			# nothing resolved, any exception), so this can never narrow a refresh
			# by accident.
			league_scope = _due_league_scope_text("soccer")
			league_scope_kwargs = {"soccer_leagues": league_scope} if league_scope else {}
			result = launch_refresh_run(
				date=meta["date"],
				sports=launch_sports,
				phase=str(meta["phase"]),
				regions=str(meta["regions"]),
				mode=str(meta["mode"]),
				execution_mode=str(meta["executionMode"]),
				launch_mode=_live_refresh_loop_launch_mode(),
				skip_mirror=bool(meta["skipMirror"]),
				mirror_only=False,
				dry_run=False,
				force_refresh=force_sim_rerun,
				force_refresh_sports=force_refresh_sports,
				wnba_only_matchups=wnba_only_matchups_arg,
				**league_scope_kwargs,
			)
			meta["ok"] = True
			if wnba_only_matchups_arg:
				meta["wnbaOnlyMatchups"] = wnba_only_matchups_arg
				print(f"[live_refresh_loop] WNBA_SCOPED_SMART_SIM_RESIM_TRIGGERED matchups={wnba_only_matchups_arg}", flush=True)
			meta["result"] = result
			if force_sim_rerun:
				print(f"[live_refresh_loop] LINEUP_INJURY_CHANGE_RESIM_TRIGGERED date={meta['date']} phase={meta['phase']}", flush=True)
		except ValueError as exc:
			meta["ok"] = False
			meta["skipped"] = True
			meta["error"] = str(exc)
			_launch_refused_before_start = isinstance(exc, RefreshRunRefused)
			# THE SILENCE THIS CLOSES. `launch_refresh_run` refuses BEFORE it
			# starts anything -- the lane is busy, or its state cannot be read
			# -- and until now that refusal existed ONLY in `meta["error"]`, a
			# field the next tick overwrites, readable solely by catching the
			# exact tick via /api/ops/live-refresh/state.
			#
			# Measured 2026-09-25 on live-odds-worker: ODDS_SWEEP_LAUNCHED
			# printed `sports=mlb,nhl count=2` at 19:24:30Z and NO run
			# containing nhl was ever created -- that line fires before the
			# launch, so it reports INTENT, not outcome. With no refusal line
			# the log positively asserted a sweep that never happened, and
			# four causes were proposed and retracted before the mutex was
			# suspected at all.
			#
			# `reason` separates a BENIGN collision (lane_busy: a real job is
			# running, this retries next tick) from a FAIL-CLOSED refusal
			# (state_unconfirmed: nothing is running and nothing will ever
			# release it, so refreshes stop permanently). Both look identical
			# in `str(exc)` and only one is an incident.
			try:
				_refusal_detail = getattr(exc, "detail", None)
				print(
					f"[live_refresh_loop] ODDS_SWEEP_REFUSED "
					f"reason={getattr(exc, 'reason_code', 'untyped')} "
					f"date={selected_date} phase={effective_phase} "
					f"sports={launch_sports or '<resolved>'} "
					f"detail={json.dumps(_refusal_detail, sort_keys=True) if _refusal_detail else '{}'} "
					f"error={exc}",
					flush=True,
				)
			except Exception:
				# Logging a refusal must never become a second failure.
				pass
		except Exception as exc:
			meta["ok"] = False
			meta["error"] = f"{type(exc).__name__}: {exc}"
			# Same reasoning as the refusal above: an unexpected launch
			# failure was equally invisible, and reads downstream as "the
			# producer never ran" rather than "the launch raised".
			try:
				print(
					f"[live_refresh_loop] ODDS_SWEEP_LAUNCH_FAILED "
					f"date={selected_date} phase={effective_phase} "
					f"sports={launch_sports or '<resolved>'} "
					f"error={type(exc).__name__}: {exc}",
					flush=True,
				)
			except Exception:
				pass

	# STARVATION FIX. A launch that produced no run must not cost a sport its
	# whole interval. `meta["ok"]` is True for a launch that RETURNED, so the
	# run's own `ok` is checked too -- a refusal comes back as a result, not as
	# an exception, and treating "returned" as "ran" is what let nhl advance its
	# 2-hour marker on a launch that created nothing (measured 2026-09-25).
	try:
		_launch_result = meta.get("result") if isinstance(meta.get("result"), dict) else None
		_launch_ran = bool(meta.get("ok")) and not meta.get("skipped")
		if _launch_ran and _launch_result is not None:
			_launch_ran = bool(_launch_result.get("ok", True))
		# THE GLOBAL MARKER. Rewound ONLY for a typed refusal, which by
		# construction is raised before `launch_refresh_run` starts anything --
		# so nothing swept, and claiming one did is simply false. A launch that
		# DIED is deliberately NOT rewound: it may have started a sweep, and the
		# record-first trade above ("a launch that dies costs one skipped
		# interval instead of a duplicate sweep", `#20`) is right for that case.
		#
		# This cannot produce a duplicate sweep: the thing that refused us is the
		# mutex, and it refuses the retry too for as long as the holder runs.
		if _launch_refused_before_start:
			if _global_launch_prior:
				write_json_file(_last_odds_refresh_launch_path(), _global_launch_prior)
				print(
					f"[live_refresh_loop] ODDS_REFRESH_LAUNCH_MARKER_REWOUND "
					f"restored_epoch={_global_launch_prior.get('epoch')}",
					flush=True,
				)
		if not _launch_ran and _pregame_marker_sports:
			_rewind_pregame_sport_sweep_epochs(_pregame_marker_prior, _pregame_marker_sports)
	except NameError:
		# The markers were never stamped on this path (skip_launch, or a
		# non-pregame phase). Nothing to rewind.
		pass

	meta["finishedAt"] = _utc_now()
	write_json_file(_meta_dir() / "latest_live_refresh_tick.json", meta)
	try:
		# PULL THE SEASON INPUTS BEFORE THE FIRST SWEEP OF THIS PROCESS.
		#
		# MEASURED 2026-09-07, twice, and it silently undid a whole day's work.
		# `_LAST_PUBLISHED_CHECKSUM` is in-process by design -- its own
		# docstring says "a restart clears this and the next sweep republishes
		# everything once". This service can NEVER rebuild the season-scoped
		# MLB inputs (arsenal / quality / batted_ball): they come from
		# `pybaseball` Statcast leaderboards, which are deliberately not in
		# this image. So it holds whatever copy it last had -- 2026-08-18 --
		# and on the first sweep after every restart it republishes that
		# THREE-WEEK-OLD copy over whatever web is serving.
		#
		#     17:53Z  cron rebuilds and publishes all three, read back OK
		#     18:38Z  this sweep, one boot later, republishes the Aug-18 copies
		#     19:07Z  my own deploy restarts the worker; it happens AGAIN
		#
		# Proven by hash: the three files live on production match the exact
		# checksums this process reports in `PUBLISH_SKIPPED_UNCHANGED`.
		# refresh-worker restarted 24+ times in three days, so this is the
		# normal case, not an edge.
		#
		# The fix is ordering, not suppression. `pull_season_artifacts()`
		# already exists and is already the way these files reach this disk;
		# it simply had no caller at process start, only before a roster
		# build. Pulling first makes the local copy current, so the blind
		# The once-per-process season pull that used to sit HERE has moved INTO
		# `sweep_changed_hot_artifacts` (`artifact_publisher.py`). It was inert
		# where it was: this is one of FOUR paths into that sweep, and on the
		# 20:11:58Z boot the live-lens loop swept first, so the guard never ran
		# and `arsenal`/`quality` reverted to 2026-08-18 anyway at 20:17:47Z --
		# on a deploy that already contained the fix.
		#
		# DELETED rather than left beside the new one, at the original author's
		# request and for the reason they gave: two half-guards read as
		# belt-and-braces while the outer one prints a reassuring line about work
		# the inner one is actually doing.
		publish_since_epoch = _hot_artifact_publish_since_epoch(tick_started_epoch=tick_started_epoch)
		sweep_result = sweep_changed_hot_artifacts(publish_since_epoch)
		meta["publishedArtifacts"] = sweep_result.published_count
		if sweep_result.all_succeeded:
			# Only advance the watermark once every candidate in this window
			# is confirmed published -- publish_hot_artifact never raises on
			# a transient failure (network blip, web service momentarily
			# unreachable), so advancing unconditionally would silently and
			# permanently skip a file that failed for a reason that would
			# have succeeded on retry. Leaving the watermark in place makes
			# the next tick re-sweep this same window, including any file
			# that failed here (re-publishing an already-succeeded file is
			# a harmless duplicate POST).
			_record_hot_artifact_publish_watermark(tick_started_epoch)
		else:
			meta["publishFailedCount"] = len(sweep_result.failed_paths)
	except Exception:
		meta["publishedArtifacts"] = 0
	return meta


def _live_refresh_loop_interval_for_meta(meta: dict[str, Any]) -> int:
	if bool(meta.get("adaptive")) and meta.get("anyLive") is not None:
		if meta.get("anyLive"):
			return _live_refresh_loop_interval_seconds()
		# Idle: wake when the next sport's own pregame interval comes due rather
		# than a fixed 900s later. See `_pregame_sports_due_in_seconds`.
		return _pregame_idle_wait_seconds(_live_refresh_loop_idle_interval_seconds(), now_epoch=time.time())
	return _live_refresh_loop_interval_seconds()


def _live_refresh_background_loop() -> None:
	status_path = _meta_dir() / "live_refresh_loop_status.json"
	while not _LIVE_REFRESH_LOOP_STOP.is_set():
		started_at = _utc_now()
		write_json_file(
			status_path,
			{
				"state": "running",
				"startedAt": started_at,
				"threadAlive": True,
			},
		)
		# `#632`: mark the tick so per-request memory attribution can exclude any
		# request it overlapped. THE TICK ONLY, never the whole iteration -- the
		# wait at the bottom must stay outside, or a loop that is mostly idle
		# would exclude every request and attribution would fall to zero without
		# saying so. The status writes either side are a few hundred bytes of
		# JSON; this call is the allocation.
		from syndicate.features.shared.memory_observability import background_work
		with background_work():
			meta = _run_live_refresh_tick()
		try:  # default off (SYNDICATE_GAME_ID_MAP); starts its own daemon thread when the file is old, never blocks the loop
			from syndicate.features.shared.game_id_map import maybe_refresh as _game_id_map_refresh
			_game_id_map_refresh()
		except Exception as exc:
			print(f"[live_refresh_loop] game_id_map hook failed: {exc!r}", flush=True)
		interval_seconds = _live_refresh_loop_interval_for_meta(meta)
		write_json_file(
			status_path,
			{
				"state": "running",
				"startedAt": started_at,
				"lastTickAt": meta.get("finishedAt"),
				"intervalSeconds": int(interval_seconds),
				"threadAlive": True,
				"lastTickOk": bool(meta.get("ok")),
				"lastTickSkipped": bool(meta.get("skipped")),
				"lastError": meta.get("error"),
				"anyLive": meta.get("anyLive"),
				"phase": meta.get("phase"),
			},
		)
		print(f"[live_refresh_loop] TICK_COMPLETE phase={meta.get('phase')} anyLive={meta.get('anyLive')} nextIntervalSeconds={interval_seconds} ok={meta.get('ok')}", flush=True)
		_LIVE_REFRESH_LOOP_STOP.wait(interval_seconds)


def start_live_refresh_background_loop() -> bool:
	global _LIVE_REFRESH_LOOP_THREAD
	if not _is_live_refresh_loop_enabled():
		return False
	werkzeug_run_main = str(os.environ.get("WERKZEUG_RUN_MAIN") or "").strip().lower()
	if werkzeug_run_main == "false" and _env_bool("FLASK_DEBUG", default=False):
		return False
	with _LIVE_REFRESH_LOOP_LOCK:
		if _LIVE_REFRESH_LOOP_THREAD is not None and _LIVE_REFRESH_LOOP_THREAD.is_alive():
			return False
		if not _acquire_process_lock():
			return False
		_LIVE_REFRESH_LOOP_STOP.clear()
		_LIVE_REFRESH_LOOP_THREAD = threading.Thread(
			target=_live_refresh_background_loop,
			name="syndicate-live-refresh-loop",
			daemon=True,
		)
		_LIVE_REFRESH_LOOP_THREAD.start()
		return True


def live_refresh_loop_status_payload() -> dict[str, Any]:
	return _status_payload()


atexit.register(_release_process_lock)