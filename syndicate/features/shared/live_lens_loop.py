from __future__ import annotations

import atexit
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from syndicate.features.shared.artifact_publisher import sweep_changed_hot_artifacts
from syndicate.features.shared.artifact_publisher import pull_hot_artifacts
from syndicate.features.mlb.live_lens import build_live_lens_snapshot_internal as _mlb_build
from syndicate.features.mlb.live_lens import live_lens_snapshot_path as _mlb_snapshot_path
from syndicate.features.mlb.live_lens import validate_live_lens_snapshot as _mlb_validate
from syndicate.features.nba.live_lens import build_live_lens_snapshot as _nba_build
from syndicate.features.nba.live_lens import live_lens_snapshot_path as _nba_snapshot_path
from syndicate.features.nba.live_lens import validate_live_lens_snapshot as _nba_validate
from syndicate.features.nfl.live_lens import build_live_lens_snapshot as _nfl_build
from syndicate.features.nfl.live_lens import live_lens_snapshot_path as _nfl_snapshot_path
from syndicate.features.nfl.live_lens import validate_live_lens_snapshot as _nfl_validate
from syndicate.features.nhl.live_resim import build_live_lens_snapshot as _nhl_build
from syndicate.features.nhl.live_resim import live_lens_snapshot_path as _nhl_snapshot_path
from syndicate.features.nhl.live_resim import validate_live_lens_snapshot as _nhl_validate
from syndicate.features.nfl.sources import default_week as _nfl_default_week
from syndicate.features.nfl.sources import latest_season as _nfl_latest_season
from syndicate.features.nfl.sources import preseason_target_week as _nfl_preseason_target_week
# #327: log_and_persist, not log_all_process_memory. These three call sites were
# the THIRD emitter -- after the two identically-named `_diag_log_all_process_memory`
# helpers were unified, these still wrote stderr only, so `live_lens_tick_*`
# stayed invisible to the ring buffer and read as zero however long anyone
# watched. `append_to_ring=False` keeps their ~6.6/min out of the time series
# (which would rotate it below the 11-42 min excursion gap) while still
# recording each stage's high-water mark.
from syndicate.features.shared.memory_observability import container_memory_current_mb
from syndicate.features.shared.memory_observability import log_and_persist_process_memory
from syndicate.features.shared.memory_observability import memory_headroom_snapshot
from syndicate.features.shared.memory_observability import release_freed_memory_to_os
from syndicate.features.shared.refresh_state_store import read_json_file
from syndicate.features.shared.refresh_state_store import reports_root
from syndicate.features.shared.refresh_state_store import write_json_file
from syndicate.features.shared.source_roots import preferred_source_roots
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.soccer.live_lens import live_lens_snapshot_path as _soccer_snapshot_path
from syndicate.features.soccer.live_lens import validate_live_lens_snapshot as _soccer_validate
from syndicate.features.wnba.live_lens import build_live_lens_snapshot as _wnba_build
from syndicate.features.wnba.live_lens import live_lens_snapshot_path as _wnba_snapshot_path
from syndicate.features.wnba.live_lens import validate_live_lens_snapshot as _wnba_validate

# Deliberate exception to this codebase's usual scripts-depend-on-syndicate
# direction: soccer's live-tick Monte Carlo orchestration (poll_league,
# _load_player_rows/_load_team_ratings reuse) already lives in
# scripts/poll_soccer_live_state.py, sharing helpers with
# scripts/build_soccer_artifacts.py -- duplicating that into syndicate/ would
# cost more (two copies of the sim-input-building logic to keep in sync)
# than importing the one entrypoint function back. Safe at runtime: every
# process that loads this module (run_refresh_worker.py / the live-odds-worker
# equivalent) already inserts REPO_ROOT onto sys.path at its own startCommand
# entrypoint, so `scripts` resolves as an importable package by the time this
# import executes.
from scripts.poll_soccer_live_state import poll_active_leagues_for_tick as _soccer_poll_active_leagues

try:
	import fcntl  # type: ignore
except Exception:
	fcntl = None

try:
	import msvcrt  # type: ignore
except Exception:
	msvcrt = None


_LIVE_LENS_LOOP_THREAD: threading.Thread | None = None
_LIVE_LENS_LOOP_LOCK = threading.Lock()
_LIVE_LENS_LOOP_STOP = threading.Event()
_LIVE_LENS_PROCESS_LOCK_HANDLE: Any | None = None

# #327 in-sweep sampler cadence. Module-level so a test can shorten it:
# the measured excursion held ~30s inside a 53.6s sweep, so 2s cannot miss
# it in production, but a unit test must not have to sleep for seconds to
# observe a spike.
_PUBLISH_SAMPLER_INTERVAL_SECONDS = 2.0


def _mlb_build_wrapper(date_str: str) -> dict[str, Any]:
	return _mlb_build(date_str)


def _nba_build_wrapper(date_str: str) -> dict[str, Any]:
	return _nba_build(date_str, limit=50)


def _wnba_build_wrapper(date_str: str) -> dict[str, Any]:
	return _wnba_build(date_str, limit=50)


# THE NFL PROJECTION FILE NEVER REACHED THIS WORKER'S DISK. It is generated on
# refresh-worker and published to web only, so the cards builder this loop calls
# found no live file here and fell back to the repo checkout's 2026-08-01
# backfill -- measured 2026-09-22, the served lens matched that file on 16/16
# week-3 games and the live file on 0/16. Pulled from web before each build,
# throttled: `pull_streamed_artifact` sends the local mtime, so an unchanged
# file is a 304 and writes nothing.
_NFL_PROJECTION_PULL_AT: dict[tuple[int, int], float] = {}
_NFL_PROJECTION_PULL_INTERVAL_SECONDS = 600.0


def _pull_nfl_projection(season: int, week: int) -> None:
	key = (int(season), int(week))
	now = time.time()
	if now - _NFL_PROJECTION_PULL_AT.get(key, 0.0) < _NFL_PROJECTION_PULL_INTERVAL_SECONDS:
		return
	_NFL_PROJECTION_PULL_AT[key] = now
	relative = f"nfl_source/smartsim2_projections_{key[0]}_wk{key[1]}.csv"
	try:
		from syndicate.features.shared.artifact_publisher import pull_streamed_artifact

		ok, written = pull_streamed_artifact(relative, timeout_seconds=30)
	except Exception as exc:  # noqa: BLE001 -- a pull must never break the lens tick
		print(f"[live_lens_loop] NFL_PROJECTION_PULL_FAILED path={relative} error={type(exc).__name__}", flush=True)
		return
	print(f"[live_lens_loop] NFL_PROJECTION_PULL path={relative} ok={ok} written={written}", flush=True)


def _persist_nfl_live_state(date_str: str) -> None:
	"""Keep the NFL live-state capture fresh, because NOTHING ELSE DOES.

	THE GAP THIS FILLS, measured 2026-09-28 with PHI @ CHI in Q2:
	`LIVE_GAME_STATE_JOIN sport=nfl supported=False reason="no live status source
	wired for nfl"`, so every NFL board row stayed `pregame` and no live
	projection or actual-so-far could attach to any of them.

	The source was never missing. `poll_nfl_live_state` parsed that game correctly
	on demand (`period=2`, `status="2:24 - 2nd"`, both scores). What was missing was
	a WRITER: the only caller was settlement's lazy capture, and it fetches ONLY
	when the record is absent or has no games --

	    if not isinstance(record, Mapping) or not record.get("games"):

	-- never when the record is merely STALE. So a capture written before kickoff
	sat unrefreshed for the entire game, and `board_enrichment._read_nfl_capture`
	must not fetch (it runs in the board cycle on a worker with an OOM history,
	`#241`). A reader that cannot fetch plus a writer that cannot refresh is no
	source at all.

	WHY HERE. This loop already ticks NFL every cycle, and the capture goes to the
	keyvalue store, which is shared across services -- so this tick on
	live-odds-worker feeds the board cycle on refresh-worker, which is the whole
	reason that backend exists.

	COST, stated rather than waved at (`worker_periodic_work_never_free` is a
	standing rule): ONE unbilled ESPN scoreboard GET per NFL tick. On a date with
	no NFL games it returns `count=0` and writes a few bytes. It is not gated on
	liveness on purpose -- every cheap liveness gate available here is itself a
	fetch or a subprocess, so gating would cost more than it saves.

	SOFT-FAILS ALWAYS. A capture is an enrichment; it must never be able to take
	down the live-lens tick that carries it.
	"""
	try:
		from scripts.poll_nfl_live_state import poll_nfl_live_state
	except Exception:  # pragma: no cover - deploy-skew guard
		return
	try:
		result = poll_nfl_live_state(date_str)
	except Exception as exc:
		print(f"[live_lens_loop] NFL_LIVE_STATE_CAPTURE status=error date={date_str} error={exc}", flush=True)
		return
	if not isinstance(result, dict):
		return
	# One line per tick, and it names the numbers the board join will read -- a
	# capture that wrote zero games and one that failed to write must not look
	# the same from the logs.
	print(
		f"[live_lens_loop] NFL_LIVE_STATE_CAPTURE status={result.get('status')} "
		f"date={result.get('date')} games={result.get('count')} finals={result.get('finals')} "
		f"reason={result.get('reason')} persist_error={result.get('persist_error')}",
		flush=True,
	)


def _nfl_build_wrapper(date_str: str) -> dict[str, Any]:
	# NFL's live-lens snapshot is week-scoped, not date-scoped like every
	# other sport this loop drives -- date_str (central_today_iso(), passed
	# uniformly to every sport's builder by _run_live_lens_tick) isn't
	# actually usable to pick a week, so resolve the currently tracked
	# season/week the same way the route's own default resolution does
	# (nfl/sources.py's latest_season()/default_week()) instead of ignoring
	# the date_str parameter silently.
	#
	# preseason_target_week() is checked FIRST -- the same real "which phase
	# is actually current" signal _build_sport_overview (home.py) and
	# _NFLDataProvider.games() already use, both fixed earlier this session.
	# default_week()/nfl_target_week() both still say "week 1" as soon as the
	# regular season is next up, even while genuinely still in preseason (no
	# regular-season game has been played yet either way) -- week number
	# alone can't tell the two phases apart. Without this, the loop would
	# resolve week=1/regular-season every single tick during preseason and
	# build_live_lens_snapshot would never see a real preseason week, even
	# though it independently re-derives the same signal itself as a second
	# line of defense.
	season = _nfl_latest_season()
	preseason_week = _nfl_preseason_target_week(season)
	week = preseason_week if preseason_week is not None else _nfl_default_week(season)
	if preseason_week is None:
		_pull_nfl_projection(season, week)
	_persist_nfl_live_state(date_str)
	return _nfl_build(week, season)


def _soccer_live_lens_tick_simulations() -> int:
	# Soccer's live tick (poll_league -> project_live_match + 2x
	# goal_in_window_probability + project_live_player_props, 4 separate
	# Monte Carlo passes per in-progress match) is architecturally the
	# soccer analog of MLB's 120-sim live resim, not WNBA/NBA's cheap
	# deterministic blend -- see _soccer_live_lens_headroom_snapshot below.
	# The standalone script's own --simulations CLI default (300, for a
	# manual/dedicated one-off run) stays unchanged; this is a separate,
	# lower default specifically for the frequent 60s-cadence tick, to keep
	# per-tick cost bounded when multiple leagues/matches are live at once.
	raw = str(os.environ.get("SYNDICATE_SOCCER_LIVE_LENS_TICK_SIMULATIONS") or "").strip()
	try:
		value = int(raw or 80)
	except Exception:
		value = 80
	return max(20, value)


def _soccer_source_root() -> Path:
	roots = preferred_source_roots(__file__, env_var="SYNDICATE_SOCCER_SOURCE_ROOT", local_dir_name="soccer_source")
	return roots[0]


def _soccer_build_wrapper(date_str: str) -> dict[str, Any]:
	root = _soccer_source_root()
	return _soccer_poll_active_leagues(
		date_str, source_root=root, out_root=root, simulations=_soccer_live_lens_tick_simulations()
	)


# `nhl` JOINED 2026-09-24 (lane `nhl-live-resim`). It is the only entry here
# whose builder is a RE-SIM rather than a state overlay: `nhl/live_resim.py`
# restarts hockeysim from the current period, clock and score. Registering it
# is what makes the tick build NHL at all -- the sport was absent from this
# tuple entirely, so no loop ever produced an NHL snapshot.
#
# ENABLING IT PUBLISHES NOTHING UNTIL THERE ARE GAMES, and it is deliberately
# enabled anyway, for the reason `_LIVE_GAMELINE_SPORTS` states about ncaaf: out
# of season the builder returns an empty `games` list, which the validator
# accepts and the join reads as a real "no live NHL games" rather than as an
# absent producer. The alternative -- register it in October -- makes those two
# failures look identical on the day it matters most.
_LIVE_LENS_SPORTS: tuple[str, ...] = ("mlb", "nba", "wnba", "soccer", "nfl", "nhl")

_LIVE_LENS_BUILDERS: dict[str, Callable[[str], dict[str, Any]]] = {
	"mlb": _mlb_build_wrapper,
	"nba": _nba_build_wrapper,
	"wnba": _wnba_build_wrapper,
	"soccer": _soccer_build_wrapper,
	"nfl": _nfl_build_wrapper,
	# No wrapper: `build_live_lens_snapshot(date_str)` already matches this
	# signature. NFL needs one only because it resolves a season/week first.
	"nhl": _nhl_build,
}

_LIVE_LENS_VALIDATORS: dict[str, Callable[[Any], bool]] = {
	"mlb": _mlb_validate,
	"nba": _nba_validate,
	"wnba": _wnba_validate,
	"soccer": _soccer_validate,
	"nfl": _nfl_validate,
	"nhl": _nhl_validate,
}

_LIVE_LENS_SNAPSHOT_PATHS: dict[str, Callable[[], Path]] = {
	"mlb": _mlb_snapshot_path,
	"nba": _nba_snapshot_path,
	"wnba": _wnba_snapshot_path,
	"soccer": _soccer_snapshot_path,
	"nfl": _nfl_snapshot_path,
	"nhl": _nhl_snapshot_path,
}


def _utc_now() -> str:
	return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# `#359`. How far back a resumed sweep will reach. Without a ceiling, a worker
# that was down overnight would wake up and try to publish every artifact touched
# since -- the unbounded-window OOM that `_MAX_PULL_WINDOW_SECONDS` exists to stop
# on the pull side, which production actually hit on 2026-07-25. A bounded resume
# that succeeds beats an unbounded one that takes the worker down.
_MAX_LIVE_LENS_PUBLISH_WINDOW_SECONDS = 2 * 3600


def _live_lens_publish_watermark_path() -> Path:
	from syndicate.features.shared.refresh_state_store import reports_root

	return reports_root() / "refresh_status" / "latest" / "live_lens_publish_watermark.json"


def _live_lens_publish_since_epoch(*, loop_started_epoch: float) -> float:
	"""Where this loop's publish sweep resumes from after a restart (`#359`).

	Absent watermark returns `loop_started_epoch` -- start tracking from now
	rather than sweeping the whole artifact history on a cold start. That is the
	same choice `_hot_artifact_publish_since_epoch` makes, and for the same
	reason: a first tick that tries to publish everything is how the 2026-07-25
	OOM began.
	"""
	from syndicate.features.shared.refresh_state_store import read_json_file

	floor = float(loop_started_epoch) - _MAX_LIVE_LENS_PUBLISH_WINDOW_SECONDS
	try:
		payload = read_json_file(_live_lens_publish_watermark_path())
	except Exception:
		# UNREADABLE IS NOT ABSENT, and the two must not share a branch. Absent
		# means "nothing was ever published, start from now"; unreadable means
		# "something probably was, and we cannot see how far" -- collapsing the
		# second onto the first silently strands whatever the last run had not
		# yet pushed, which is the exact defect this function exists to fix.
		# Resuming from the bounded floor costs at most one idempotent window.
		return floor
	try:
		stored = float(payload.get("epoch")) if isinstance(payload, dict) and payload.get("epoch") is not None else None
	except (TypeError, ValueError):
		# A present-but-malformed stamp is closer to unreadable than to absent,
		# for the same reason.
		return floor
	if stored is None or stored <= 0.0:
		return float(loop_started_epoch)
	return max(stored, floor)


def _record_live_lens_publish_watermark(epoch: float) -> None:
	from syndicate.features.shared.refresh_state_store import write_json_file

	try:
		write_json_file(_live_lens_publish_watermark_path(), {"epoch": float(epoch), "recordedAt": _utc_now()})
	except Exception:
		# Must never take the loop down. Worst case the watermark does not
		# advance and the next sweep re-publishes a window it already sent,
		# which is idempotent -- the failure mode this replaces was the
		# opposite, and permanent.
		pass


def _env_bool(name: str, *, default: bool = False) -> bool:
	raw = str(os.environ.get(name) or "").strip().lower()
	if not raw:
		return bool(default)
	return raw in {"1", "true", "yes", "on"}


def _meta_dir() -> Path:
	path = reports_root() / "live_lens_loop"
	path.mkdir(parents=True, exist_ok=True)
	return path


def _process_lock_path() -> Path:
	return _meta_dir() / "live_lens_background_loop.lock"


def _release_process_lock() -> None:
	global _LIVE_LENS_PROCESS_LOCK_HANDLE
	handle = _LIVE_LENS_PROCESS_LOCK_HANDLE
	if handle is None:
		return
	_LIVE_LENS_PROCESS_LOCK_HANDLE = None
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
	global _LIVE_LENS_PROCESS_LOCK_HANDLE
	if _LIVE_LENS_PROCESS_LOCK_HANDLE is not None:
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
		_LIVE_LENS_PROCESS_LOCK_HANDLE = handle
		return True
	except Exception:
		try:
			handle.close()
		except Exception:
			pass
		return False


def _wnba_live_box_base_url() -> str:
	"""Where the live player box is fetched from.

	Web serves it; this loop runs on a worker. Configurable because the
	worker-to-web hostname is an internal one in production and the public one
	everywhere else -- hardcoding either breaks the other.

	The fleet (`scripts/local_production.py`) sets both keys to its local web. The
	last resort is that same local web, never the retired Render host (lane
	render-retirement, 2026-11-15).
	"""
	return str(
		os.environ.get("SYNDICATE_WNBA_LIVE_BOX_BASE_URL")
		or os.environ.get("SYNDICATE_INTERNAL_WEB_BASE_URL")
		or "http://127.0.0.1:10000"
	).strip().rstrip("/")


def _capture_wnba_live_player_box(date_str: str) -> None:
	"""One live player-box capture for the date: ask web, store only a non-empty answer. NEVER RAISES.

	Moved out of `_run_live_lens_tick` unchanged (lane wnba-boxscore-polling-per-date)
	so the per-date skip there is one `if`, and a test can see whether this ran.
	"""
	try:
		from scripts.capture_wnba_live_player_box import fetch as _capture_fetch
		from scripts.capture_wnba_live_player_box import (
			artifact_relative_path as _capture_path,
			summarize as _capture_summarize,
		)
		# ALIASED, and that is load-bearing rather than style. `write_json_file`
		# is imported at module scope. When this body lived inside
		# `_run_live_lens_tick`, importing it again there bound it as a LOCAL for
		# the whole enclosing function, so the snapshot write -- which every sport
		# reaches and which runs BEFORE this for mlb/soccer -- raised
		# UnboundLocalError.
		#
		# MEASURED IN PRODUCTION 2026-08-21 18:49Z, mid-slate:
		#   latestTick.ok=false, mlb AND soccer both
		#   "UnboundLocalError: cannot access local variable 'write_json_file'"
		# No live-lens snapshot was written for ANY sport while two soccer
		# matches were in play, so every downstream live join read an absent
		# artifact and correctly reported zero. Kept aliased here too, so the
		# body can move back without re-learning that.
		from syndicate.features.shared.refresh_state_store import (
			data_root as _kv_data_root,
			write_json_file as _kv_write_json_file,
		)

		_payload = _capture_fetch(_wnba_live_box_base_url(), date_str)
		_counts = _capture_summarize(_payload)
		if _counts["games"] and _counts["players_with_stats"]:
			_kv_write_json_file(
				_kv_data_root() / _capture_path(date_str),
				{"date": date_str, "source": "wnba/api/live_player_boxscore",
				 "counts": {k: _counts[k] for k in ("games", "players_with_stats")},
				 "per_game": _counts["per_game"], "payload": _payload},
			)
			print(f"[live_lens_loop] WNBA_LIVE_BOX_CAPTURED date={date_str} "
			      f"games={_counts['games']} players={_counts['players_with_stats']}", flush=True)
		else:
			print(f"[live_lens_loop] WNBA_LIVE_BOX_EMPTY date={date_str} "
			      f"games={_counts['games']} players={_counts['players_with_stats']} "
			      "-- nothing written", flush=True)
	except Exception as exc:
		print(f"[live_lens_loop] WNBA_LIVE_BOX_FAILED date={date_str} "
		      f"{type(exc).__name__}: {exc}", flush=True)


def _is_live_lens_loop_enabled() -> bool:
	return _env_bool("SYNDICATE_ENABLE_LIVE_LENS_LOOP", default=False)


def _live_lens_loop_interval_seconds() -> int:
	raw = str(os.environ.get("SYNDICATE_LIVE_LENS_INTERVAL_SECONDS") or "").strip()
	try:
		value = int(raw or 60)
	except Exception:
		value = 60
	return max(5, int(value))


def _mlb_live_lens_memory_gate_enabled() -> bool:
	return _env_bool("SYNDICATE_LIVE_LENS_MEMORY_GATE_ENABLED", default=True)


def _mlb_live_lens_min_headroom_bytes() -> int:
	# #124 root cause (2026-07-30): this used to default to 1800, copy-pasted
	# from live_refresh_loop.py's _odds_refresh_min_headroom_bytes(), which is
	# deliberately calibrated to the worst WNBA-refresh-leg RSS spike measured
	# in production (~1528MB) -- a much heavier operation than this gate
	# guards. 1800MB required headroom on a 2048MB container left only 248MB
	# of the whole container "allowed" to be in use at any time, which
	# live-odds-worker's steady-state baseline (~700-900MB) never satisfied --
	# hence the ~80%+ tick-failure rate, all of it reason=low_headroom (33/33
	# sampled failures over 40h, zero exceptions/invalid_snapshot). Paired 100
	# real before/after-build memory snapshots the same day: estimate_live's
	# actual per-tick cost was 0-13MB. 300MB keeps the same "worst measured +
	# margin" calibration philosophy, just applied to what this gate actually
	# guards instead of a different, heavier operation's number.
	raw = str(os.environ.get("SYNDICATE_LIVE_LENS_MIN_HEADROOM_MB") or "").strip()
	try:
		value = int(raw or 300)
	except Exception:
		value = 300
	return max(0, value) * 1024 * 1024


def _soccer_live_lens_memory_gate_enabled() -> bool:
	return _env_bool("SYNDICATE_SOCCER_LIVE_LENS_MEMORY_GATE_ENABLED", default=True)


def _soccer_live_lens_min_headroom_bytes() -> int:
	# Soccer's tick (poll_active_leagues_for_tick -> poll_league per active
	# league) runs up to 4 separate Monte Carlo passes per in-progress match
	# (project_live_match, 2x goal_in_window_probability,
	# project_live_player_props), same class of per-tick cost as MLB's real
	# resim -- unlike WNBA/NBA's cheap logistic blend, which stays ungated.
	# 300MB starts from the same calibration philosophy #124 already
	# established for MLB (worst-measured-cost + margin), but this specific
	# number is NOT yet backed by a real production measurement of soccer's
	# per-tick RSS delta the way MLB's is -- there was no live match in
	# progress to measure against when this was built. Revisit with a real
	# measurement (log_all_process_memory before/after a live soccer tick)
	# once matches are actually running through this path in production;
	# do not let this number silently drift into being treated as measured.
	raw = str(os.environ.get("SYNDICATE_SOCCER_LIVE_LENS_MIN_HEADROOM_MB") or "").strip()
	try:
		value = int(raw or 300)
	except Exception:
		value = 300
	return max(0, value) * 1024 * 1024


def _soccer_live_lens_headroom_snapshot() -> dict[str, Any] | None:
	if not _soccer_live_lens_memory_gate_enabled():
		return None
	return memory_headroom_snapshot(_soccer_live_lens_min_headroom_bytes())


# THE SOCCER LENS HOST RESERVE (lane layer2-live-rail, 2026-11-29; user "proceed with solving all the issues").
#
# On the fleet the gate above compares the role's summed process-tree RSS with SYNDICATE_LOCAL_MEMORY_LIMIT_MB
# 3,072, a declared Render-era budget that nothing enforces (no cgroup; an OOM kill acts on the VM). Measured:
# 581 of 1,028 soccer lens ticks on 11-28 skipped `low_headroom` (56.5%), and on 11-29 the lens sat frozen from
# 12:15 PM CST for 47+ min with six matches in play (tree 3,622 MB, headroom -550 MB). The HOST is not that
# full: 15.7 GB, MemAvailable 2.67 GB at that reading.
#
# With SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB set, a tick the declared budget refuses still runs when the
# host's MemAvailable covers the reserve PLUS the tick's own floor (_soccer_live_lens_min_headroom_bytes). Only
# on the declared-budget path (`_local_memory_limit_active`): under a real cgroup the cgroup limit is what kills,
# and this never applies. Absent / 0 / junk = OFF = the gate exactly as before. A set value below
# _SOCCER_HOST_RESERVE_FLOOR_MB is raised to it, so a typo cannot turn the reserve into nothing.
# Every refused snapshot it is asked about prints SOCCER_LENS_HOST_RESERVE, granted or not, so a reading can
# count both.
_SOCCER_HOST_RESERVE_ENV = "SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB"
_SOCCER_HOST_RESERVE_FLOOR_MB = 1024


def _soccer_live_lens_host_reserve_mb() -> int:
	raw = str(os.environ.get(_SOCCER_HOST_RESERVE_ENV) or "").strip()
	try:
		value = int(float(raw)) if raw else 0
	except (TypeError, ValueError):
		return 0
	if value <= 0:
		return 0
	return max(_SOCCER_HOST_RESERVE_FLOOR_MB, value)


def _soccer_live_lens_host_override(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
	"""A refused soccer snapshot, re-judged against the HOST when the reserve switch is on. Off: the same object."""
	if snapshot is None or snapshot.get("sufficient", True):
		return snapshot
	reserve_mb = _soccer_live_lens_host_reserve_mb()
	if reserve_mb <= 0:
		return snapshot
	from syndicate.features.shared import memory_observability as _mo

	if not _mo._local_memory_limit_active():
		return snapshot
	floor_bytes = _soccer_live_lens_min_headroom_bytes()
	available = _mo.host_mem_available_bytes()
	needed = reserve_mb * 1024 * 1024 + floor_bytes
	granted = available is not None and available >= needed
	judged = dict(snapshot)
	judged["declared_sufficient"] = False
	judged["host_override"] = granted
	judged["host_available_mb"] = None if available is None else round(available / 1024 / 1024, 1)
	judged["host_reserve_mb"] = reserve_mb
	judged["host_needed_mb"] = round(needed / 1024 / 1024, 1)
	if granted:
		judged["sufficient"] = True
	print(
		f"[LIVE_LENS_TICK_DIAG] SOCCER_LENS_HOST_RESERVE granted={granted} "
		f"host_available_mb={judged['host_available_mb']} needed_mb={judged['host_needed_mb']} "
		f"reserve_mb={reserve_mb} declared_headroom_mb={snapshot.get('headroom_mb')} "
		f"declared_current_mb={snapshot.get('current_mb')}",
		flush=True,
	)
	return judged


def _wnba_live_lens_memory_gate_enabled() -> bool:
	return _env_bool("SYNDICATE_WNBA_LIVE_LENS_MEMORY_GATE_ENABLED", default=True)


def _wnba_live_lens_min_headroom_bytes() -> int:
	"""CALIBRATED FROM A REAL PRODUCTION MEASUREMENT, as this file already
	instructed -- see `_mlb_live_lens_headroom_snapshot`'s own comment:

	    "WNBA's builder now also computes a real live win-probability ... but
	     deliberately still isn't gated here -- that computation is a clock
	     parse + one logistic call + one blend, not a sampling loop, so its cost
	     is expected to be negligible like NBA's. If real measurement ever shows
	     otherwise, calibrate a WNBA-specific gate from that measurement --
	     never copy this function's number."

	Real measurement now shows otherwise. live-odds-worker (2Gi), 2026-08-08:

	    03:03:54   581.5MB   live_lens_tick_after_build_nba
	    03:04:01  1644.1MB   live_lens_tick_after_build_wnba   <- +1,062MB

	One step, the single largest allocation on that service, and the ONLY
	ungated builder in the tick. It OOM-killed the container repeatedly and
	then crash-looped: boots at 03:07:56, 03:09:09, 03:10:31, 03:12:07.

	1200MB was the measured 1,062MB plus ~13% margin.

	RE-CALIBRATED 2026-08-08 to 300MB, and the reason is the one this file keeps
	learning: THE STAGE IT GUARDS CHANGED EIGHT MINUTES AFTER THE NUMBER WAS SET.
	`44008605` landed at 22:24 CDT and removed the `build_cards_page_context`
	call that the 1,062MB was a measurement OF; `56d67061` set 1200MB at 22:16
	against a builder that no longer exists in that form. A threshold calibrated
	to a deleted cost is the #124 defect wearing new clothes.

	What the guarded step costs NOW, measured on refresh-worker (4096MB) across
	all 7 WNBA ticks 2026-08-08 18:00-21:45Z (before -> after_build, container):

	    595.3 ->  748.8   (+153.5)      793.7 ->  863.3   (+69.6)
	    703.9 ->  792.5   ( +88.7)      765.4 ->  857.8   (+92.4)
	    708.0 ->  797.2   ( +89.3)     1051.0 -> 1122.9   (+71.9)
	                                   1105.8 -> 1179.0   (+73.2)

	Worst 153.5MB, mean ~91MB. 300MB is worst-measured + ~95% margin -- the same
	"worst measured + margin" philosophy #124 established, applied to what this
	gate actually guards. It now matches MLB's number by CONVERGENCE, not by
	copying: two different builders were separately measured into the same
	neighbourhood.

	It did not fire once in that window (0 of 7 skipped, headroom 2.9-3.5GB), so
	this is not the cause of the WNBA live-lens regression -- see
	`load_published_cards_page_context` for what was. It is still worth fixing:
	refresh-worker also holds the MLB daily sim, and a 1200MB bar on a service
	that has been measured past 1.4GB resident would silently skip a ~90MB step
	at exactly the moment a live slate is running.
	"""
	raw = str(os.environ.get("SYNDICATE_WNBA_LIVE_LENS_MIN_HEADROOM_BYTES") or "").strip()
	try:
		return max(0, int(raw)) if raw else 300 * 1024 * 1024
	except ValueError:
		return 300 * 1024 * 1024


def _wnba_live_lens_headroom_snapshot() -> dict[str, Any] | None:
	if not _wnba_live_lens_memory_gate_enabled():
		return None
	return memory_headroom_snapshot(_wnba_live_lens_min_headroom_bytes())


def _mlb_live_lens_headroom_snapshot() -> dict[str, Any] | None:
	# Guards the MLB builder only: it's the one sport whose build reaches
	# estimate_live (a real Monte Carlo resim, 120 sims per live game,
	# in-process, no batching) via _persist_live_lens_report. NBA/WNBA builders
	# don't run a comparable heavy resim, so gating them too would just add
	# unnecessary staleness risk without a matching memory benefit -- the same
	# over-scoping mistake already made (and reverted) for the WNBA
	# odds-refresh mutex.
	#
	# Phase 4 (2026-07-30): WNBA's builder now also computes a real live
	# win-probability (_build_wnba_game_lens/_wnba_live_margin_win_prob in
	# wnba/live_lens.py), but deliberately still isn't gated here -- that
	# computation is a clock parse + one logistic call + one blend, not a
	# sampling loop, so its cost is expected to be negligible like NBA's. If
	# real measurement ever shows otherwise, calibrate a WNBA-specific gate
	# from that measurement -- never copy this function's number (that's
	# the exact #124 mistake this file's own history already made once).
	if not _mlb_live_lens_memory_gate_enabled():
		return None
	return memory_headroom_snapshot(_mlb_live_lens_min_headroom_bytes())


def _tally_mlb_live_mc_sources(snapshot: Any) -> dict[str, int]:
	# estimate_live's own failures are swallowed by a bare except in the
	# vendor code with zero logging -- the "source" field on each gameLens
	# lane (live_mc / live_projection / segment_projection) is the only signal
	# that survives. Tallying it here, once per tick, makes the real
	# success/fallback rate observable through the existing tick-status
	# plumbing instead of requiring a live API probe to find out.
	tally: dict[str, int] = {}
	games = snapshot.get("games") if isinstance(snapshot, dict) else None
	if not isinstance(games, list):
		return tally
	for game in games:
		if not isinstance(game, dict):
			continue
		lanes = game.get("gameLens")
		if not isinstance(lanes, list):
			continue
		for lane in lanes:
			if not isinstance(lane, dict):
				continue
			source = str(lane.get("source") or "unknown")
			tally[source] = tally.get(source, 0) + 1
	return tally


def _run_live_lens_tick_for_sport(sport: str, date_str: str) -> dict[str, Any]:
	meta: dict[str, Any] = {"sport": sport, "date": date_str, "startedAt": _utc_now()}
	# This loop runs independently of live_refresh_loop.py's own tick, on its own
	# interval, in the same process (live-odds-worker) -- and had no memory
	# instrumentation of its own. Confirmed elsewhere that the main tick's RSS
	# stays flat (~100-110MB) at every checkpoint while the container still
	# restarts roughly once per cycle with nothing visible in between; this is
	# the leading remaining candidate for where that gap is going.
	try:
		log_and_persist_process_memory(f"live_lens_tick_before_{sport}", append_to_ring=False, sport=sport, date=date_str)
		if sport == "mlb":
			headroom_snapshot = _mlb_live_lens_headroom_snapshot()
			if headroom_snapshot is not None and not headroom_snapshot["sufficient"]:
				meta["ok"] = False
				meta["skipped"] = True
				meta["reason"] = "low_headroom"
				meta["memoryHeadroom"] = headroom_snapshot
				# TEMPORARY diagnostic (todo.md #124 follow-up) -- the third
				# ok=False path, missed by the first pass of this diagnostic
				# (which only covered the exception and invalid_snapshot
				# branches, neither of which fired even once across 12
				# measured failing ticks). print, not logger.info. Remove
				# once the actual failure mode is confirmed.
				print(f"[LIVE_LENS_TICK_DIAG] sport={sport} ok=False reason=low_headroom headroom={headroom_snapshot}", flush=True)
				return meta
		if sport == "soccer":
			headroom_snapshot = _soccer_live_lens_host_override(_soccer_live_lens_headroom_snapshot())
			if headroom_snapshot is not None and headroom_snapshot.get("host_override") is True:
				meta["memoryHeadroom"] = headroom_snapshot
			if headroom_snapshot is not None and not headroom_snapshot["sufficient"]:
				meta["ok"] = False
				meta["skipped"] = True
				meta["reason"] = "low_headroom"
				meta["memoryHeadroom"] = headroom_snapshot
				# THE ONLY ONE OF THREE GATES THAT FIRED SILENTLY.
				#
				# MLB prints this line above and WNBA prints it below; soccer
				# returned bare. WNBA's own comment in this same block states the
				# rule -- "a gate that fires silently cannot be told from a builder
				# that never ran" -- and soccer was the instance that rule describes
				# and did not cover.
				#
				# It cost real time on 2026-08-17. The soccer live lens was dead for
				# every league with a match in play (a `TypeError` in the poller,
				# fixed in `6bdc50de`), and this gate was a live suspect that could
				# not be cleared from the logs -- `SYNDICATE_SOCCER_LIVE_LENS_MEMORY_
				# GATE_ENABLED` is ABSENT on all three services, which means ENABLED
				# (`_env_bool(default=True)`) at a 300MB floor, so "the gate is
				# tripping" was the reasonable first hypothesis. Falsifying it needed
				# the keyvalue tick state; one log line would have done it.
				#
				# print, not logger.info: `logger.info` does not reach Render's
				# collector (CLAUDE.md). Same shape as its two siblings so all three
				# grep alike -- deliberately NOT marked TEMPORARY like MLB's, because
				# this one is not a diagnostic for a specific incident: an unobservable
				# skip is a permanent defect in a gate whose whole job is to skip.
				print(f"[LIVE_LENS_TICK_DIAG] sport=soccer ok=False reason=low_headroom headroom={headroom_snapshot}", flush=True)
				return meta
		if sport == "wnba":
			# The LAST ungated builder, and measurement showed it is the most
			# expensive one on this service by a wide margin: +1,062MB in a
			# single step (581.5 -> 1644.1MB, 2026-08-08), which OOM-killed a
			# 2Gi container and then crash-looped it.
			#
			# The two sports that already had gates are the cheap ones here
			# (MLB +97MB, soccer negligible on the same tick). The gates were
			# placed by reasoning about which builder LOOKED heavy -- a resim
			# loop -- and WNBA's was exempted for looking like "a clock parse
			# plus one logistic call". Printed, like MLB's, because a gate that
			# fires silently cannot be told from a builder that never ran.
			headroom_snapshot = _wnba_live_lens_headroom_snapshot()
			if headroom_snapshot is not None and not headroom_snapshot["sufficient"]:
				meta["ok"] = False
				meta["skipped"] = True
				meta["reason"] = "low_headroom"
				meta["memoryHeadroom"] = headroom_snapshot
				print(f"[LIVE_LENS_TICK_DIAG] sport=wnba ok=False reason=low_headroom headroom={headroom_snapshot}", flush=True)
				return meta
		if sport == "wnba":
			# CAPTURE BEFORE BUILD, so the lens consumes THIS tick's live player
			# box rather than the previous one's. The builder itself never
			# fetches -- that is the inversion its own docstring names -- so the
			# producer has to run here, immediately before the consumer.
			#
			# Placed AFTER the headroom gate above deliberately: a tick that is
			# about to skip the WNBA build should not spend an HTTP call first.
			#
			# NEVER FATAL. A capture failure leaves the lens without `liveProps`,
			# which degrades to the pre-phase-4 behaviour and is reported by name
			# ("producer not wired") rather than as a zero. The capture itself
			# refuses to store an empty payload, so a quiet slate writes nothing.
			#
			# PER-DATE SKIP (lane wnba-boxscore-polling-per-date, 2026-11-17). A
			# date the WNBA schedule lists NO game on is not asked about: in the
			# offseason this request was ~1,000-1,160 a day to web, every answer
			# an empty 199 bytes at 0.7-1.1 s (p50/p90) of a web worker. The
			# decision is the DATE's (`wnba_slate_verdict`), never the sport's or
			# the season's, and an UNKNOWN schedule polls exactly as before and
			# says why -- an unreadable slate must not turn polling off for a
			# date that has games. Nothing is lost by the skip: the builder below
			# reads this capture only for the date's games, and there are none.
			_wnba_slate = None
			try:
				from syndicate.features.wnba.slate_schedule import wnba_slate_verdict as _wnba_slate_verdict

				_wnba_slate = _wnba_slate_verdict(date_str)
			except Exception as exc:
				print(f"[live_lens_loop] WNBA_LIVE_BOX_SLATE_UNKNOWN date={date_str} reason=verdict_failed "
				      f"{type(exc).__name__}: {exc} -- polling", flush=True)
			if _wnba_slate is not None and _wnba_slate.skip:
				print(f"[live_lens_loop] WNBA_LIVE_BOX_SKIPPED date={date_str} {_wnba_slate.log_fields()} "
				      "-- no request to web", flush=True)
			elif _wnba_slate is not None and _wnba_slate.unknown:
				print(f"[live_lens_loop] WNBA_LIVE_BOX_SLATE_UNKNOWN date={date_str} {_wnba_slate.log_fields()} "
				      "-- polling", flush=True)
			if _wnba_slate is None or not _wnba_slate.skip:
				_capture_wnba_live_player_box(date_str)
		if sport in ("nba", "wnba"):
			# `#514` Phase B: ATTACK MOMENTUM CAPTURE, basketball's analogue of the
			# soccer `momentum` block that `poll_soccer_live_state` writes into
			# `live_state_<date>.json`.
			#
			# HERE, not inside the sport builders, for two reasons. The builders for
			# both basketball sports are CONSUMERS -- `wnba/live_lens.py:460` was
			# deliberately turned into consume-do-not-rebuild after a rebuild inside
			# the tick cost +1,062MB in one step and crash-looped a 2Gi container --
			# so a fetch belongs at the producer position the WNBA live-box capture
			# above already occupies, not behind a builder. And `wnba/live_lens.py`
			# is claimed by another open lane.
			#
			# Placed AFTER the WNBA headroom gate for the same reason that gate
			# precedes the box capture: a tick about to skip the build should not
			# spend HTTP calls first.
			#
			# NEVER FATAL, and it must not be: this is capture, nothing reads it yet,
			# and a momentum failure taking down the live-lens tick would trade a
			# feature nobody consumes for one every sport depends on.
			#
			# NO `from ... import write_json_file` HERE. The block above records what
			# that costs: a function-local rebinding of a module-level name made the
			# snapshot write raise UnboundLocalError for EVERY sport in production
			# (2026-08-21 18:49Z). Every name below is new to this function.
			try:
				from scripts.poll_basketball_momentum import poll as _momentum_poll
				from syndicate.features.shared.refresh_state_store import (
					data_root as _momentum_data_root,
				)

				_momentum_payload = _momentum_poll(
					sport, date_str, out_root=_momentum_data_root(), dry_run=False
				)
				# `with_series` alongside `count`, because a slate with no live games
				# and a slate we fetched but could not read are both "0 charts" and
				# only one of them is a defect.
				print(
					f"[live_lens_loop] BASKETBALL_MOMENTUM sport={sport} date={date_str} "
					f"games={_momentum_payload.get('count')} "
					f"with_series={_momentum_payload.get('with_series')}",
					flush=True,
				)
			except Exception as exc:
				print(
					f"[live_lens_loop] BASKETBALL_MOMENTUM_FAILED sport={sport} "
					f"date={date_str} {type(exc).__name__}: {exc}",
					flush=True,
				)
		builder = _LIVE_LENS_BUILDERS[sport]
		validator = _LIVE_LENS_VALIDATORS[sport]
		path_fn = _LIVE_LENS_SNAPSHOT_PATHS[sport]
		snapshot = builder(date_str)
		log_and_persist_process_memory(f"live_lens_tick_after_build_{sport}", append_to_ring=False, sport=sport, date=date_str)
		if sport == "nba":
			# NBA LIVE BOX CAPTURE, for `bet_status_nba` (the portfolio's live
			# stat-vs-line column and settlement). AFTER the build, not before as
			# WNBA's is: this reuses the live tick's own ESPN summary fetch, whose
			# 15 s cache the build has just warmed. It does not go through web --
			# web's NBA box endpoint returns no players on a web dyno (measured on
			# the fleet 2026-10-24); see `nba/live_player_box.py`.
			#
			# NEVER FATAL, and `capture` never raises; this guard is for the import.
			# No `write_json_file` import here: see the UnboundLocalError note above.
			try:
				from syndicate.features.nba.live_player_box import capture as _nba_box_capture

				_box = _nba_box_capture(date_str)
				print(
					f"[live_lens_loop] NBA_LIVE_BOX_CAPTURED date={date_str} written={_box.get('written')} "
					f"games={_box.get('games')} live={_box.get('live')} final={_box.get('final')} "
					f"players={_box.get('players')} fetched={_box.get('fetched')} carried={_box.get('carried')}"
					f"{' reason=' + str(_box['reason']) if _box.get('reason') else ''}"
					f"{' error=' + str(_box['error']) if _box.get('error') else ''}",
					flush=True,
				)
			except Exception as exc:
				print(f"[live_lens_loop] NBA_LIVE_BOX_FAILED date={date_str} {type(exc).__name__}: {exc}", flush=True)
		if not validator(snapshot):
			meta["ok"] = False
			meta["skipped"] = True
			meta["reason"] = "invalid_snapshot"
			# TEMPORARY diagnostic (todo.md #124 follow-up) -- MLB's tick
			# fails ~80% of the time (2/11 succeeded in one measured window)
			# while NBA/WNBA never fail, and meta["error"]/meta["reason"]
			# were only ever written to latest_live_lens_tick.json (itself
			# keyvalue-routed, unreadable without the admin token). print,
			# not logger.info -- see other #124 diagnostics for why. Remove
			# once the actual failure mode is confirmed.
			if sport == "mlb":
				games = snapshot.get("games") if isinstance(snapshot, dict) else None
				print(
					f"[LIVE_LENS_TICK_DIAG] sport={sport} ok=False reason=invalid_snapshot "
					f"is_dict={isinstance(snapshot, dict)} games_type={type(games).__name__} "
					f"games_len={len(games) if isinstance(games, list) else None}",
					flush=True,
				)
			return meta
		if sport == "mlb":
			meta["liveMcSources"] = _tally_mlb_live_mc_sources(snapshot)
		write_json_file(path_fn(), snapshot)
		meta["ok"] = True
		meta["path"] = str(path_fn())
	except Exception as exc:
		meta["ok"] = False
		meta["error"] = f"{type(exc).__name__}: {exc}"
		if sport == "mlb":
			import traceback

			print(
				f"[LIVE_LENS_TICK_DIAG] sport={sport} ok=False error={type(exc).__name__}: {exc}\n{traceback.format_exc()}",
				flush=True,
			)
	finally:
		meta["finishedAt"] = _utc_now()
		log_and_persist_process_memory(f"live_lens_tick_after_{sport}", append_to_ring=False, sport=sport, date=date_str, ok=bool(meta.get("ok")))
	return meta


def _live_lens_active_sports() -> tuple[str, ...]:
	"""Which of the REGISTERED sports this service should actually tick.

	`_LIVE_LENS_SPORTS` is the registry -- what has a builder, a validator and a
	snapshot path. It is not, and was being used as, the answer to "what should
	this service work on". Measured 2026-08-08: refresh-worker's
	`SYNDICATE_ACTIVE_SPORTS` is `mlb,wnba,soccer,nfl`, yet the loop built NBA
	every cycle at 1.6-42s and up to +321MB for a sport with no August slate --
	roughly 10% of the long cycles. Nothing reconciled the two lists, and
	`SYNDICATE_ACTIVE_SPORTS` was read in only two places, both web navigation
	(`syndicate/app.py`, `blueprints/home.py`).

	TWO DELIBERATE REFUSALS TO LET CONFIG SILENCE THE LOOP, because a background
	stage that stops for a config reason and says nothing is the defect this
	module keeps shipping:

	  * UNSET means tick everything registered. It does NOT mean fall back to
	    `home.py`'s `"mlb,wnba"` default, which would silently drop soccer, nfl
	    and nba from the tick on any service that forgot the variable.
	  * A value that matches NOTHING (a typo, a renamed sport) also ticks
	    everything, rather than ticking nothing. An empty intersection is far
	    more likely to be a mistake than an intention.

	Either way the skipped set is reported on every tick -- see `_run_live_lens_tick`.
	"""
	raw = str(os.environ.get("SYNDICATE_ACTIVE_SPORTS") or "").strip()
	if not raw:
		return _LIVE_LENS_SPORTS
	configured = {part.strip().lower() for part in raw.split(",") if part.strip()}
	active = tuple(sport for sport in _LIVE_LENS_SPORTS if sport in configured)
	return active or _LIVE_LENS_SPORTS


def _run_live_lens_tick() -> dict[str, Any]:
	date_str = central_today_iso()
	active_sports = _live_lens_active_sports()
	skipped_sports = [sport for sport in _LIVE_LENS_SPORTS if sport not in active_sports]
	results = {sport: _run_live_lens_tick_for_sport(sport, date_str) for sport in active_sports}
	meta = {
		"startedAt": _utc_now(),
		"date": date_str,
		"activeSports": list(active_sports),
		# Named, not merely absent. A sport missing from `results` is
		# indistinguishable from a sport whose tick never got that far, and
		# "not configured for this service" and "failed" must not share a
		# spelling.
		"skippedSports": skipped_sports,
		"results": results,
		"ok": all(bool(result.get("ok")) for result in results.values()),
	}
	if "mlb" in active_sports:
		# FINAL PASS ON PAST MLB REPORTS (2026-09-10, lane `mlb-lens-final-status`).
		# This tick writes TODAY's report only, so a game still running at the
		# midnight-Central roll kept a mid-game row in yesterday's report for good
		# -- and on web, which holds no feed payload for a past date, that row IS
		# the date's status (9 games on 7 of 9 dates, 09-01..09-09).
		#
		# AFTER the sports, so a slow StatsAPI can never delay today's lens; and
		# inside the tick, so the publish sweep the caller runs next carries a
		# rewritten report to web this same cycle. Imported here rather than at
		# module scope: a NEW name, so it cannot shadow a module-level one (the
		# UnboundLocalError recorded in `_run_live_lens_tick_for_sport`).
		#
		# NEVER FATAL, and `ok` is left alone: this is repair work on past dates,
		# and a StatsAPI outage must not read as a failed live tick.
		try:
			from syndicate.features.mlb import live_lens_final_pass as _mlb_final_pass

			meta["mlbFinalPass"] = _mlb_final_pass.finalize_recent_mlb_live_lens_reports(date_str)
		except Exception as exc:
			meta["mlbFinalPass"] = {"error": f"{type(exc).__name__}: {exc}"}
			print(f"[live_lens_loop] MLB_LIVE_LENS_FINAL_PASS_FAILED {type(exc).__name__}: {exc}", flush=True)
	meta["finishedAt"] = _utc_now()
	write_json_file(_meta_dir() / "latest_live_lens_tick.json", meta)
	return meta


def _live_lens_publish_enabled() -> bool:
	return _env_bool("SYNDICATE_LIVE_LENS_LOOP_PUBLISH_ARTIFACTS", default=True)


def _live_lens_pull_enabled() -> bool:
	# #128: live-odds-worker never calls pull_hot_artifacts anywhere else --
	# that only runs inside the intelligence-state background loop, which
	# this service deliberately does NOT own (SYNDICATE_ENABLE_INTELLIGENCE_
	# STATE_BACKGROUND_LOOP is false here, true on refresh-worker, "so
	# exactly one service owns the loop"). Confirmed live: MLB's
	# build_cards_page_context ran fine on this service (schedule/status/
	# matchup all correct) but its own source_title came back "MLB cards
	# unavailable" -- daily_summary_<date>_locked_policy.json (the file
	# _live_props_from_card ultimately depends on, see #124 item 3) was
	# never on this service's disk because nothing here had ever asked web
	# for it. pull_hot_artifacts is watermark-incremental plus a repair pass
	# for exactly this "permanently missing, not merely stale" case, and
	# never raises -- safe to call every tick.
	return _env_bool("SYNDICATE_LIVE_LENS_LOOP_PULL_ARTIFACTS", default=True)


def _live_lens_malloc_trim_enabled() -> bool:
	# Lane `live-odds-worker-oom`, 2026-09-12. ON by default, because an
	# opt-in needs an env write AND a deploy on Render and would arrive one
	# incident late. `SYNDICATE_LIVE_LENS_MALLOC_TRIM=false` is the off switch.
	return _env_bool("SYNDICATE_LIVE_LENS_MALLOC_TRIM", default=True)


def _release_freed_memory_after(stage: str, *, collect_first: bool) -> None:
	"""Hand freed heap back to the kernel after a stage that parsed a big body.

	WHY HERE. Measured on live-odds-worker 2026-09-12 (stage samples, two
	lifetimes that ended in `oomKilled`): this loop's process steps up
	+130-260MB across `live_lens_pull` -- `pull_hot_artifacts` reads each export
	envelope whole and `json.loads` it (`*2026_09_12*` alone: 18 changed files,
	32.7 MiB) -- and a further +146-171MB around the publish sweep, then never
	comes back down, plateauing at 1.0-1.3GB. The service ran with no
	`malloc_trim` and uncapped arenas; refresh-worker's identical trim returns
	30-129MB per call. `MALLOC_TRIM reason=post_live_lens_*` is the proof line.

	Never raises: an allocator hint must not cost the tick it follows.
	"""
	if not _live_lens_malloc_trim_enabled():
		return
	try:
		release_freed_memory_to_os(f"post_{stage}", collect_first=collect_first)
	except Exception as exc:  # pragma: no cover - release_freed_memory_to_os never raises
		print(f"[live_lens_loop] MALLOC_TRIM_FAILED stage={stage} {type(exc).__name__}: {exc}", flush=True)


def _live_lens_background_loop() -> None:
	status_path = _meta_dir() / "live_lens_loop_status.json"
	interval_seconds = _live_lens_loop_interval_seconds()
	# live_lens_loop runs on live-odds-worker, which has its own disk separate
	# from the web service's (Render gives each service its own mount even at
	# the same path) -- writing live_lens_projections_*.jsonl/live_lens_signals_
	# *.jsonl here does nothing for web's read side without an explicit publish.
	# Bounded to files changed since the previous tick so a slow cycle doesn't
	# repeatedly re-scan/re-publish the same unchanged files.
	#
	# THE WATERMARK MUST BE STAMPED AT THE PUBLISH, NOT AT THE CYCLE START, and
	# for four months it was stamped at the cycle start. Every file the tick
	# writes has an mtime in [cycle_start, publish_start], which is strictly
	# GREATER than a watermark set to cycle_start -- so the next cycle matched
	# all of them again and re-sent everything the previous cycle had just sent.
	# Each artifact went over the wire at least twice.
	#
	# Measured on refresh-worker 2026-08-08 21:31-22:05Z (n=8, deploy-free):
	# publish was 48-74s per cycle at 73-103 artifacts, on a 246s median cycle
	# whose configured interval is 60s -- so this was ~20-30% of the loop's wall
	# clock with roughly half of it a resend, on the tick's own thread, ahead of
	# every subsequent build.
	#
	# Stamping at publish_start (not after the publish returns) is deliberate:
	# anything written DURING the sweep is then picked up next cycle rather than
	# skipped. The bias stays on the safe side -- at worst one extra send, never
	# a dropped file. There is no threshold here and nothing to tune; a guessed
	# interval on this call is exactly the kind of number that silently disables
	# the stage it guards.
	# `#359`: PERSISTED, not in-process. This was `time.time()`, which made the
	# watermark reset to boot time on every restart -- so every artifact written
	# before a deploy became permanently unpublishable, since each later sweep's
	# floor is later still. Measured 2026-08-11: la_liga's 08-16 recommendations
	# were written at 21:43:56Z and published 20s later, while 08-15 was written
	# at 21:54:14Z, missed its sweep, and was still serving the 2026-07-20
	# projections 20 minutes and two reboots later. Same league, same code path.
	#
	# `live_refresh_loop._hot_artifact_publish_since_epoch` fixed exactly this on
	# the OTHER publish path, for this same artifact family, and its docstring
	# says so: "the file can permanently never satisfy `mtime >= since_epoch_seconds`
	# again ... recommendations_2026-07-18.csv existed on the worker's disk from a
	# clean, completed refresh run but never reached the web service." This loop
	# was written afterwards and reintroduced the bug it had already solved.
	#
	# Its OWN watermark file, deliberately not the one live_refresh_loop keeps:
	# both loops run on refresh-worker and sweep the same allowlist, so a shared
	# floor would let whichever swept first advance past files the other had not
	# published yet -- reintroducing the same permanent skip through a side door.
	last_publish_epoch = _live_lens_publish_since_epoch(loop_started_epoch=time.time())
	while not _LIVE_LENS_LOOP_STOP.is_set():
		started_at = _utc_now()
		started_epoch = time.time()
		# Resolved ONCE per cycle and reused by the #327 samples below. The
		# per-sport `live_lens_tick_*` sites take `date_str` from
		# _run_live_lens_tick's own scope; this loop has no such binding, so
		# referencing that name here is a NameError -- and the first sample sits
		# outside the pull's try/except, which would have killed the loop thread
		# rather than just losing a sample.
		cycle_date = central_today_iso()
		if _live_lens_pull_enabled():
			# #327. One of the TWO uninstrumented gaps in this loop. Everything
			# between the per-sport `live_lens_tick_*` samples was covered; the
			# artifact pull at cycle start and the publish sweep below were not,
			# and both move real bytes through this process.
			#
			# append_to_ring=False throughout, matching the per-sport sites: the
			# ring is a time series whose coverage shrinks with sample rate, and
			# the excursions being hunted arrive 11-42 minutes apart. Adding ~4
			# samples/cycle to the ring would buy instrumentation by spending
			# the window the instrument exists to observe. High-water still
			# records, so these stages are visible from web.
			log_and_persist_process_memory("live_lens_pull_before", append_to_ring=False, date=cycle_date)
			try:
				# 30 s, EXPLICITLY, while the board build's default is 90 s. This pull runs
				# inline before the tick below; a slow web walk at 90 s per date pattern
				# could delay the ~60 s tick by minutes and stale the soccer live
				# aggregate the Layer 2 chips read. A timed-out pull here costs one tick
				# of artifact freshness and does not advance the watermark.
				pulled_count = pull_hot_artifacts(date_str=central_today_iso(), timeout_seconds=30)
				if pulled_count:
					print(f"[live_lens_loop] pulled_hot_artifacts count={pulled_count}", flush=True)
			except Exception as exc:
				print(f"[live_lens_loop] pull_hot_artifacts_failed error={type(exc).__name__}: {exc}", flush=True)
				pulled_count = None
			# AFTER the except, so a failed pull still reports what it left
			# behind -- a pull that raises partway through has still allocated.
			log_and_persist_process_memory(
				"live_lens_pull_after",
				append_to_ring=False,
				date=cycle_date,
				pulled_count=pulled_count if isinstance(pulled_count, int) else None,
			)
			# AFTER the sample, so `live_lens_pull_after` stays the before-trim
			# reading and the MALLOC_TRIM line carries what came back. No gc: the
			# envelope is freed by refcount, and a full collect every cycle is
			# cost the pull does not need.
			_release_freed_memory_after("live_lens_pull", collect_first=False)
		meta = _run_live_lens_tick()
		if _live_lens_publish_enabled():
			# #327. THE GAP THIS ITEM POINTED AT. The last per-sport sample
			# (`live_lens_tick_after_<last sport>`) precedes TICK_COMPLETE by
			# ~18s, and this sweep is what runs inside that window -- measured
			# by this file's own comment at 48-74s per cycle across 73-103
			# artifacts. Every one is read into memory to be POSTed, and none of
			# it was visible to any instrument.
			#
			# Recorded as a candidate, NOT a cause: the #327 excursions are
			# in-process, 493-878MB, and four other explanations have already
			# been eliminated. This is the largest unlit region adjacent to
			# them, which makes it the right place to look and not an answer.
			sweep_published = sweep_failed = publish_elapsed = None
			# #327, IN-SWEEP SAMPLING. The before/after pair below is blind to a
			# transient allocated and released INSIDE the sweep -- measured
			# 2026-08-10, a 94-artifact 53.6s sweep whose endpoints read +152MB
			# while a mid-sweep sample caught +970MB and container 3459.1MB
			# (84% of cap). I eliminated the publish path on those endpoints and
			# had to retract it.
			#
			# ONE cgroup file read per artifact, not a process walk: the walk is
			# what makes log_and_persist_process_memory too expensive to call in
			# here, and container_memory_mb is the figure the OOM killer acts on
			# anyway. Peak and the artifact index it landed on ride out on the
			# existing after-sample -- no new log lines, no ring cost.
			# A TIMER THREAD, not a per-artifact callback. Two reasons, and the
			# second is why this shape was chosen over threading a hook through
			# sweep_changed_hot_artifacts:
			#
			# 1. It samples on WALL CLOCK, so it also sees time spent inside a
			#    single large artifact's POST -- a per-artifact callback only
			#    fires between files and is blind to a spike within one.
			# 2. It requires NO signature change to the sweep. Adding an
			#    optional kwarg there broke three tests in
			#    test_live_lens_loop_publish_watermark, whose `_publish(since)`
			#    double takes one positional arg -- the second time this change
			#    disturbed that file. A test double is a signature contract, and
			#    instrumentation is not worth changing one.
			sweep_peak: dict[str, float | None] = {"peak_mb": None, "samples": 0}
			sweep_sampler_stop = threading.Event()

			def _sample_during_sweep() -> None:
				while not sweep_sampler_stop.is_set():
					current = container_memory_current_mb()
					if current is not None:
						sweep_peak["samples"] = int(sweep_peak["samples"] or 0) + 1
						if sweep_peak["peak_mb"] is None or current > float(sweep_peak["peak_mb"]):
							sweep_peak["peak_mb"] = current
					# One cgroup file read per interval is negligible next to the
					# sweep's own work; see the constant for why 2s is safe.
					sweep_sampler_stop.wait(_PUBLISH_SAMPLER_INTERVAL_SECONDS)

			sweep_sampler = threading.Thread(
				target=_sample_during_sweep, name="live-lens-publish-sampler", daemon=True
			)
			log_and_persist_process_memory("live_lens_publish_before", append_to_ring=False, date=cycle_date)
			sweep_sampler.start()
			try:
				# sweep_changed_hot_artifacts, NOT the publish_changed_hot_artifacts
				# wrapper. `publish_hot_artifact` NEVER RAISES -- a network blip or
				# an unreachable web service returns False and is logged -- so
				# "did not throw" is not "everything went through", and this call
				# site was advancing its watermark on the weaker of the two.
				# `HotArtifactSweepResult.all_succeeded` exists for exactly this
				# and its own docstring names the failure: "a caller that advances
				# a persisted watermark on any non-raising return would
				# permanently skip a file that failed for a transient reason".
				# That was still true here after the watermark fix above.
				#
				# CAPTURED HERE, not before `log_and_persist_process_memory`
				# above. `#327`'s in-sweep sampler was inserted between the two
				# and reads the clock itself, so a capture taken before it
				# stamped the watermark one tick EARLIER than this sweep's true
				# start -- harmless in production (a watermark that is early is
				# still safe, never late), but it broke
				# `test_the_watermark_is_stamped_at_the_publish_not_the_cycle_
				# start`'s exact-equality invariant, measured 2026-08-25.
				publish_started_epoch = time.time()
				sweep = sweep_changed_hot_artifacts(last_publish_epoch)
				sweep_published = int(sweep.published_count or 0)
				sweep_failed = len(sweep.failed_paths or ())
				# Read the clock ONCE and share it with the sample below. Taking
				# a second reading there would be free in production and is not
				# free in test: test_live_lens_loop_publish_watermark drives a
				# fake clock that ticks +1 per call and asserts the resulting
				# watermark sequence, so an extra read shifts [1,3,6] to [1,3,7]
				# and fails a test whose subject this change does not touch.
				publish_elapsed = round(time.time() - publish_started_epoch, 1)
				if sweep.published_count or sweep.failed_paths:
					print(
						f"[live_lens_loop] published_hot_artifacts count={sweep.published_count} "
						f"failed={len(sweep.failed_paths)} "
						f"window_seconds={round(publish_started_epoch - last_publish_epoch, 1)} "
						f"elapsed_seconds={publish_elapsed}",
						flush=True,
					)
				# Advance ONLY past a window every candidate in which is confirmed
				# published. A failure then retries next cycle instead of vanishing
				# -- the same reasoning pull_hot_artifacts already applies to its
				# own persisted watermark.
				if sweep.all_succeeded:
					last_publish_epoch = publish_started_epoch
					# `#359`: persist it, so a restart resumes from here instead
					# of from boot time. Written only on the all-succeeded branch,
					# preserving the retry behaviour the in-process version
					# already had -- this changes how far the watermark SURVIVES,
					# not when it advances.
					_record_live_lens_publish_watermark(publish_started_epoch)
			except Exception as exc:
				print(f"[live_lens_loop] publish_hot_artifacts_failed error={type(exc).__name__}: {exc}", flush=True)
			# Stop the sampler before sampling: it must not still be running
			# while the after-sample is taken, and it must stop even if the
			# sweep raised -- a daemon thread left spinning would outlive the
			# cycle and keep reading the cgroup forever.
			sweep_sampler_stop.set()
			sweep_sampler.join(timeout=5.0)
			# Outside the try, so a sweep that raised is still measured. It
			# carries the sweep's own counts: a peak of N megabytes means
			# something different at 5 artifacts than at 103, and reading that
			# off one line beats correlating two log streams by timestamp.
			log_and_persist_process_memory(
				"live_lens_publish_after",
				append_to_ring=False,
				date=cycle_date,
				published_count=sweep_published,
				failed_count=sweep_failed,
				elapsed_seconds=publish_elapsed,
				peak_container_mb_in_sweep=sweep_peak["peak_mb"],
				peak_sample_count=sweep_peak["samples"],
			)
			# Once per cycle WITH a collect: the tick's builds run between the two
			# trims and can leave cycle garbage that refcounting does not free.
			_release_freed_memory_after("live_lens_publish", collect_first=True)
		write_json_file(
			status_path,
			{
				"state": "running",
				"startedAt": started_at,
				"lastTickAt": meta.get("finishedAt"),
				"intervalSeconds": int(interval_seconds),
				"threadAlive": True,
				"lastTickOk": bool(meta.get("ok")),
				"results": meta.get("results"),
			},
		)
		summary = {sport: result.get("ok") for sport, result in (meta.get("results") or {}).items()}
		print(
			f"[live_lens_loop] TICK_COMPLETE results={summary} "
			f"skipped={meta.get('skippedSports') or []} "
			f"nextIntervalSeconds={interval_seconds}",
			flush=True,
		)
		_LIVE_LENS_LOOP_STOP.wait(interval_seconds)


def start_live_lens_loop() -> bool:
	global _LIVE_LENS_LOOP_THREAD
	if not _is_live_lens_loop_enabled():
		return False
	with _LIVE_LENS_LOOP_LOCK:
		if _LIVE_LENS_LOOP_THREAD is not None and _LIVE_LENS_LOOP_THREAD.is_alive():
			return False
		if not _acquire_process_lock():
			return False
		_LIVE_LENS_LOOP_STOP.clear()
		_LIVE_LENS_LOOP_THREAD = threading.Thread(
			target=_live_lens_background_loop,
			name="syndicate-live-lens-loop",
			daemon=True,
		)
		_LIVE_LENS_LOOP_THREAD.start()
		# The NBA native live re-sim runs in ITS OWN thread (`nba/live_resim.py` says why): tens of seconds per game
		# would stall every other sport's lens here. It starts only when SYNDICATE_NBA_LIVE_RESIM is on (absent = off).
		try:
			from syndicate.features.nba.live_resim import start_nba_live_resim_loop

			start_nba_live_resim_loop()
		except Exception as exc:  # noqa: BLE001 -- never let the NBA thread stop the shared loop starting
			print(f"[live_lens_loop] NBA_LIVE_RESIM_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)
		# The NCAAB native live re-sim (`ncaab/live_resim.py`, P4) runs in ITS OWN thread for the same reason, and
		# rotates through a 50-150 game slate across ticks. Only when SYNDICATE_NCAAB_LIVE_RESIM is on (absent = off).
		try:
			from syndicate.features.ncaab.live_resim import start_ncaab_live_resim_loop

			start_ncaab_live_resim_loop()
		except Exception as exc:  # noqa: BLE001 -- never let the NCAAB thread stop the shared loop starting
			print(f"[live_lens_loop] NCAAB_LIVE_RESIM_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)
		# The WNBA native live re-sim (`wnba/live_resim.py`, P5) -- its own thread for the same reason. It feeds the
		# WNBA game lens in wnba/cards.py. Only when SYNDICATE_WNBA_LIVE_RESIM is on (absent = off).
		try:
			from syndicate.features.wnba.live_resim import start_loop as start_wnba_live_resim_loop

			start_wnba_live_resim_loop()
		except Exception as exc:  # noqa: BLE001 -- never let the WNBA thread stop the shared loop starting
			print(f"[live_lens_loop] WNBA_LIVE_RESIM_LOOP_START_FAILED {type(exc).__name__}: {exc}", flush=True)
		return True


def live_lens_loop_status_payload() -> dict[str, Any]:
	status_path = _meta_dir() / "live_lens_loop_status.json"
	latest_tick_path = _meta_dir() / "latest_live_lens_tick.json"
	return {
		"enabled": _is_live_lens_loop_enabled(),
		"intervalSeconds": int(_live_lens_loop_interval_seconds()),
		"threadAlive": bool(_LIVE_LENS_LOOP_THREAD is not None and _LIVE_LENS_LOOP_THREAD.is_alive()),
		"latestStatus": read_json_file(status_path) or {},
		"latestTick": read_json_file(latest_tick_path) or {},
	}


atexit.register(_release_process_lock)
