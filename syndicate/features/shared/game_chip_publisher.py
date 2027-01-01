"""Publish the scoreboard chips on their OWN cadence, not the board build's. `#632`.

WHY THIS EXISTS, measured on refresh-worker 2026-09-08. The chips web serves are
written once per `build_layer2_shortlist`, so their cadence IS the heavy board
build's cadence. Consecutive `GAME_CHIPS_PUBLISHED` for the ONE date web reads
(`central_today_iso()`) ran a **24.1 minute median, range 12.6-32.2**, against
the endpoint's **120 s** freshness threshold -- 12x over. Per date matters: the
worker alternates today and tomorrow, so an all-dates gap understates what web
sees by ~2x.

The consequence is on web, and it is why this is worth new worker work at all:
`/api/board/game-chips` returned `source=inline_artifact_stale` on 5 of 5 probes,
so EVERY request ran the per-sport (and per-league x 2-matchday, for soccer)
fan-out inline at 5-9 s a build, and 20% of organic requests to that route
exceeded the 5 s health-check budget.

THE CHIPS DEPEND ON NONE OF THE BOARD BUILD. `layer2_shortlist.py` says so in its
own comment -- they are built from per-sport provider payloads, not from the
grid, the candidates or the cards. The coupling bought nothing and cost the
scoreboard ~24 minutes of staleness.

WHY NOT JUST RAISE THE THRESHOLD. `SYNDICATE_GAME_CHIP_ARTIFACT_MAX_AGE_SECONDS`
would make the endpoint accept a staler artifact and stop fanning out. `#564`'s
comment already names that trade -- "favour the worker and accept a staler
scoreboard". It hides the symptom (the scoreboard really would be ~24 min old),
so it is the fallback, not the fix.

THIS IS NEW PERIODIC WORK ON A 4 GB WORKER WITH AN OOM HISTORY, and `#241` is the
precedent where exactly that caused a restart loop. So it is bounded three ways,
and every refusal is NAMED rather than silent:

  1. An interval gate, default 120 s, floored at 60 s.
  2. A HEADROOM gate using the same `memory_headroom_snapshot` the odds-refresh
     and live-lens gates use. UNMEASURABLE HEADROOM COUNTS AS INSUFFICIENT --
     mapping "unknown" onto the permissive branch is how a failed read becomes a
     relaxed rule with nothing emitted.
  3. ONE date only (`central_today_iso()`), because that is the only date the
     endpoint reads. Publishing tomorrow's chips here would double the cost for a
     date nobody is serving yet.

It never raises. A failure must leave the board exactly as it found it -- web
still has its own inline build, so this degrades rather than breaks.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable

# Enough headroom for one chip fan-out with room to spare. The chip build is far
# cheaper than the shortlist stage (14-27 s, +27..181 MB) that
# `_LAYER2_MIN_SAFE_HEADROOM_BYTES` is sized for, but this floor is deliberately
# NOT smaller: the failure being guarded is an OOM kill of the whole worker, and
# being generous costs a skipped publish while being tight costs the service.
_MIN_HEADROOM_BYTES = 600 * 1024 * 1024

_state: dict[str, Any] = {
    "last_publish_at": 0.0,
    "last_date": "",
    "publishes": 0,
    "skips": {},
}


def publish_interval_seconds() -> float:
    """Seconds between chip publishes. 120 s default, 60 s floor.

    120 s matches the endpoint's own `_game_chip_artifact_max_age_seconds`, so a
    publish lands inside the window the reader already treats as authoritative.
    The floor exists because this is WORKER work: lowering it to 5 s would be a
    duty-cycle change disguised as a config tweak.
    """
    raw = str(os.environ.get("SYNDICATE_GAME_CHIP_PUBLISH_SECONDS") or "").strip()
    if raw:
        try:
            return max(60.0, float(raw))
        except (TypeError, ValueError):
            pass
    return 120.0


def enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_GAME_CHIP_PUBLISH_ENABLED") or "").strip().lower()
    if not raw:
        return True
    return raw in {"1", "true", "yes", "on"}


# HOST OVERRIDE (2027-01-01). On the fleet the declared ceiling (SYNDICATE_LOCAL_MEMORY_LIMIT_MB, 8,960 MB for the
# refresh-worker) is a number nothing enforces: there is no cgroup, and an OOM kill acts on the VM's MemAvailable. By
# 10 AM CT on 2027-01-01 the worker had climbed to its declared ceiling, and this gate skipped 92 of 101 ticks (gaps of 5 to
# 25 minutes between writes) while the host had 16 GB free. A snapshot the declared ceiling refuses is re-judged against the
# HOST: it passes only when MemAvailable covers this gate's own floor PLUS a reserve. An unreadable MemAvailable refuses.
# Display data only: the chips carry scores, clocks and the live re-sim; nothing here picks, prices or stakes a bet.
# `SYNDICATE_GAME_CHIP_HOST_RESERVE_MB`: default 2048; 0 (or "off") turns the override off and restores the declared-only gate.
_HOST_RESERVE_DEFAULT_MB = 2048


def host_reserve_mb() -> int:
    raw = str(os.environ.get("SYNDICATE_GAME_CHIP_HOST_RESERVE_MB") or "").strip().lower()
    if not raw:
        return _HOST_RESERVE_DEFAULT_MB
    if raw in {"off", "no", "false"}:
        return 0
    try:
        return max(0, int(float(raw)))
    except (TypeError, ValueError):
        return _HOST_RESERVE_DEFAULT_MB


def _host_override(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
    """A refused snapshot, re-judged against the host. Sufficient snapshots (and None) come back as they were."""
    if not snapshot or snapshot.get("sufficient", False):
        return snapshot
    reserve_mb = host_reserve_mb()
    if reserve_mb <= 0:
        return snapshot
    try:
        from syndicate.features.shared import memory_observability as _mo

        if not _mo._local_memory_limit_active():
            return snapshot            # a real cgroup ceiling is in force: that number IS the limit, keep it
        available = _mo.host_mem_available_bytes()
    except Exception:
        return snapshot
    needed = reserve_mb * 1024 * 1024 + _MIN_HEADROOM_BYTES
    granted = available is not None and available >= needed
    judged = dict(snapshot)
    judged["declared_sufficient"] = False
    judged["host_override"] = granted
    judged["host_available_mb"] = None if available is None else round(available / 1024 / 1024, 1)
    judged["host_needed_mb"] = round(needed / 1024 / 1024, 1)
    if granted:
        judged["sufficient"] = True
        print(
            "[game_chip_publisher] CHIP_PUBLISH_HOST_OVERRIDE "
            f"declared_headroom_mb={snapshot.get('headroom_mb')} host_available_mb={judged['host_available_mb']} "
            f"host_needed_mb={judged['host_needed_mb']}",
            flush=True,
        )
    return judged


def _note_skip(reason: str) -> None:
    _state["skips"][reason] = int(_state["skips"].get(reason, 0)) + 1


def publisher_state() -> dict[str, Any]:
    """Counters for a reader. `skips` is per REASON, so a publisher that is
    skipping forever cannot look like one that is merely idle."""
    return {
        "last_publish_at": _state["last_publish_at"],
        "last_date": _state["last_date"],
        "publishes": _state["publishes"],
        "skips": dict(_state["skips"]),
        "interval_seconds": publish_interval_seconds(),
    }


def _default_sports() -> list[str]:
    from syndicate.features.shared.game_chip_scoreboard import GAME_CHIP_DEFAULT_SPORTS

    return sorted(set(GAME_CHIP_DEFAULT_SPORTS))


def maybe_publish_game_chips(
    *,
    now: float | None = None,
    force: bool = False,
    build: Callable[[str, list[str]], list] | None = None,
    write: Callable[[str, list], Any] | None = None,
    today: Callable[[], str] | None = None,
    headroom: Callable[[int], Any] | None = None,
    sports: list[str] | None = None,
) -> dict[str, Any] | None:
    """Publish today's chips if the interval has elapsed and memory allows.

    Returns a small result dict when it published, else None. NEVER RAISES.

    The collaborators are injectable so the tests can drive the gates without a
    provider registry, an artifact tree or a cgroup. The gates ARE the thing
    under test, and a test needing production wiring to reach them would not be
    run.
    """
    try:
        if not enabled():
            _note_skip("disabled")
            return None

        # WORKER ONLY, by the same authority the layer2 fast path uses rather
        # than a second copy of the test. Running this inside a web request
        # would reinstate exactly the request-path fan-out `#545` removed.
        try:
            from syndicate.features.shared.request_path_guard import (
                refuse_if_compute_in_request_path,
            )
        except ImportError:
            pass
        else:
            try:
                refuse_if_compute_in_request_path("game_chip_publish")
            except Exception:
                _note_skip("request_path")
                return None

        moment = float(now if now is not None else time.time())
        interval = publish_interval_seconds()
        last = float(_state.get("last_publish_at") or 0.0)
        if not force and last and (moment - last) < interval:
            _note_skip("interval")
            return None

        if headroom is None:
            from syndicate.features.shared.memory_observability import (
                memory_headroom_snapshot,
            )

            headroom = memory_headroom_snapshot
        snapshot = _host_override(headroom(_MIN_HEADROOM_BYTES))
        # None means headroom COULD NOT BE MEASURED. That counts as insufficient.
        if not snapshot or not snapshot.get("sufficient", False):
            _note_skip("headroom")
            print(
                "[game_chip_publisher] CHIP_PUBLISH_SKIPPED reason=headroom "
                f"headroom_mb={'unmeasurable' if not snapshot else snapshot.get('headroom_mb')}",
                flush=True,
            )
            return None

        if today is None:
            from syndicate.features.shared.timezone import central_today_iso

            today = central_today_iso
        selected_date = str(today() or "").strip()
        if not selected_date:
            _note_skip("no_date")
            return None

        chip_sports = list(sports) if sports else _default_sports()
        if build is None:
            from syndicate.features.shared.game_chip_scoreboard import build_game_chips

            build = build_game_chips
        if write is None:
            from pipeline.intelligence_state import write_game_chips

            write = write_game_chips

        started = time.time()
        chips = build(selected_date, chip_sports) or []
        # AN EMPTY BUILD IS NOT PUBLISHED. Overwriting a good artifact with zero
        # chips blanks every sport's strip, and a chip-less strip is
        # indistinguishable from a sport with no games -- the exact confusion
        # `#545` called out. A stale scoreboard beats an empty one.
        if not chips:
            _note_skip("empty_build")
            print(
                "[game_chip_publisher] CHIP_PUBLISH_SKIPPED reason=empty_build "
                f"date={selected_date}",
                flush=True,
            )
            return None

        write(selected_date, chips)
        gap = (moment - last) if last else None
        _state["last_publish_at"] = moment
        _state["last_date"] = selected_date
        _state["publishes"] = int(_state["publishes"]) + 1
        print(
            f"[game_chip_publisher] CHIP_PUBLISH_TICK date={selected_date} "
            f"chips={len(chips)} build_ms={round((time.time() - started) * 1000.0, 1)} "
            f"gap_s={'first' if gap is None else round(gap, 1)} "
            f"interval_s={interval}",
            flush=True,
        )
        try:
            maybe_close_prior_date(selected_date, build=build, write=write, now=moment)
        except Exception:  # noqa: BLE001 -- closing yesterday must never cost today's publish
            pass
        return {"date": selected_date, "chips": len(chips), "gap_seconds": gap}
    except Exception as exc:  # pragma: no cover - never costs the worker loop
        _note_skip(type(exc).__name__)
        print(
            f"[game_chip_publisher] CHIP_PUBLISH_FAILED error={type(exc).__name__}: {exc}",
            flush=True,
        )
        return None



# CLOSE YESTERDAY (lane past-date-chips-latency, todo #871, 2026-12-03). This publisher writes TODAY only, so a game
# still live at the 06:00Z Central roll stays `live` in yesterday's artifact forever. The past-date serve then finds
# no newer artifact listing it and REBUILDS THAT WHOLE SPORT INLINE on every request for that date: 11-25 (5 NBA + 2
# NCAAB live at the last write) cost 4.6-6.4 s CPU plus an ESPN call per GET, and 11-29's NBA roll did the same.
# Here the worker, after its own publish, rebuilds only yesterday's still-open SPORTS and rewrites yesterday's
# artifact once each such game reads terminal. Default ON since 12-03 (was off): yesterday's live chips also feed the rail's prior-date
# live carry (`intelligence._prior_date_live_chips`, lane layer2-rail-monitor), which stops carrying a game once
# its artifact copy is final; the live-rail owner found nothing depends on it (12-03).
PRIOR_DATE_CLOSE_ENV = "SYNDICATE_GAME_CHIP_CLOSE_PRIOR_DATE"
_PRIOR_DATE_CLOSE_INTERVAL_S = 600.0
_TERMINAL = frozenset({"final", "postponed", "cancelled", "canceled"})


def prior_date_close_enabled() -> bool:
    """Absent = ON (user "Yes, turn it on" 2026-12-03 22:36Z, after the live-rail owner found the carry adds a
    scoreboard chip only: no board rows, no money path). `off` restores the old publisher."""
    return str(os.environ.get(PRIOR_DATE_CLOSE_ENV) or "").strip().lower() not in {"off", "0", "false", "no"}


def maybe_close_prior_date(
    today_value: str,
    *,
    build: Callable[[str, list[str]], list],
    write: Callable[[str, list], Any],
    read: Callable[[str], Any] | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Rewrite yesterday's chip artifact with each still-open same-day chip replaced by a TERMINAL rebuild.

    None when off, throttled (10 min), nothing open, or nothing closed yet. Rebuilds only the open sports; a chip
    the rebuild does not show terminal stays as it was (no live->live churn, no new chips)."""
    if not prior_date_close_enabled():
        return None
    moment = float(now if now is not None else time.time())
    if moment - float(_state.get("last_prior_close_at") or 0.0) < _PRIOR_DATE_CLOSE_INTERVAL_S:
        return None
    from datetime import date as _date, timedelta

    from syndicate.features.shared.game_chip_scoreboard import _chip_day

    try:
        prior = (_date.fromisoformat(str(today_value)) - timedelta(days=1)).isoformat()
    except ValueError:
        return None
    if read is None:
        from pipeline.intelligence_state import read_game_chips

        read = read_game_chips
    payload = read(prior)
    chips = payload.get("chips") if isinstance(payload, dict) else None
    if not isinstance(chips, list) or not chips:
        return None

    def ident(chip: dict) -> tuple[str, str]:
        return str(chip.get("sport") or "").strip().lower(), str(chip.get("game_key") or "").strip()

    open_positions = [
        i for i, chip in enumerate(chips)
        if isinstance(chip, dict) and ident(chip)[1] and _chip_day(chip, prior) == prior
        and str(chip.get("state") or "").strip().lower() not in _TERMINAL
    ]
    if not open_positions:
        return None
    _state["last_prior_close_at"] = moment
    sports = sorted({ident(chips[i])[0] for i in open_positions})
    rebuilt = {ident(c): c for c in (build(prior, sports) or []) if isinstance(c, dict) and ident(c)[1]}
    out = list(chips)
    closed = 0
    for i in open_positions:
        fresh = rebuilt.get(ident(chips[i]))
        if fresh is not None and str(fresh.get("state") or "").strip().lower() in _TERMINAL:
            out[i] = dict(fresh)
            closed += 1
    print(
        f"[game_chip_publisher] CHIP_PRIOR_DATE_CLOSE date={prior} open={len(open_positions)} closed={closed} "
        f"sports={','.join(sports)}",
        flush=True,
    )
    if not closed:
        return None
    write(prior, out)
    return {"date": prior, "open": len(open_positions), "closed": closed}


_thread_lock = threading.Lock()
_thread: threading.Thread | None = None
_thread_stop = threading.Event()


def _publisher_loop() -> None:
    """Own clock, because THE CALLER'S CLOCK IS THE PROBLEM.

    MEASURED before writing this: the worker's `LOOP_ITERATION` fires every
    **1-18 minutes, median ~15** -- it blocks on the board build and on its own
    condition wait. So calling `maybe_publish_game_chips()` from that tick would
    inherit exactly the cadence this exists to fix. A dedicated thread is the
    only way to reach a 120 s publish interval.

    It is deliberately dumb: sleep, try, repeat. Every real decision (interval,
    headroom, empty build) lives in `maybe_publish_game_chips`, so this loop
    cannot develop a second, divergent set of gates.
    """
    while not _thread_stop.is_set():
        try:
            maybe_publish_game_chips()
        except Exception:
            # `maybe_publish_game_chips` already swallows and names its own
            # failures; this is the belt for anything that escapes it. A dead
            # publisher thread would be silent forever.
            pass
        # Poll at half the interval so a publish lands close to when it is due
        # without the thread becoming its own duty-cycle problem. Bounded at 30 s
        # so a long interval does not make shutdown sluggish.
        _thread_stop.wait(timeout=min(30.0, max(5.0, publish_interval_seconds() / 2.0)))


def ensure_publisher_thread() -> bool:
    """Start the publisher thread once. Returns True if it is running.

    Idempotent and safe to call from every loop tick -- which is exactly how it
    is wired, so the existing tick bootstraps it and nothing else has to know
    about a new lifecycle.
    """
    global _thread
    if not enabled():
        return False
    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return True
        _thread_stop.clear()
        _thread = threading.Thread(
            target=_publisher_loop, name="game-chip-publisher", daemon=True
        )
        _thread.start()
        print(
            "[game_chip_publisher] CHIP_PUBLISHER_THREAD_STARTED "
            f"interval_s={publish_interval_seconds()}",
            flush=True,
        )
        return True


def stop_publisher_thread(timeout: float = 5.0) -> None:
    """For tests and a clean shutdown."""
    global _thread
    _thread_stop.set()
    with _thread_lock:
        thread = _thread
        _thread = None
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout)


def _reset_for_tests() -> None:
    _state["last_publish_at"] = 0.0
    _state["last_date"] = ""
    _state["publishes"] = 0
    _state["skips"] = {}
