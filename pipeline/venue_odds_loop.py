"""Venue price refresh on the VENUE's cadence, not the board build's.

WHY THIS EXISTS. `run_kalshi_odds_refresh()` had exactly ONE production caller
-- inside `_compute_board_publication_response` -- and
`run_polymarket_odds_refresh()` had none at all once the boot-only hook was
retired (`fcdc5c57`). So each venue's configured interval was unreachable:

    kalshi     DEFAULT_REFRESH_INTERVAL_SECONDS = 120
    polymarket DEFAULT_REFRESH_INTERVAL_SECONDS = 300
    board build period, MEASURED 2026-08-27 21:19-22:17Z: 680-874s

A 120-second interval enforced by a caller that comes around every 11-15
minutes is not a 120-second interval. The board loop was setting the venue
cadence, and the board build's period is set by OddsAPI's rate limit and the
cost of hydrating MLB -- neither of which has anything to do with how often it
is useful to re-read Kalshi's book.

WHAT THIS DOES NOT DO: it does not remove the board build's call. That call
self-gates -- `run_kalshi_odds_refresh` returns the cached markets when it is
inside its interval -- so once this loop is keeping the artifact warm, the
board build's call becomes a CACHE READ rather than a fetch, with no edit to
the build path at all. Removing it would also remove `join_to_board`'s input
for no gain.

OFF BY DEFAULT, and that is not timidity. This worker has 110 OOM kills on
record and `worker_periodic_work_never_free` is a standing rule here: `#241`
put the service into a restart loop by adding periodic work to it. So this
starts only when `SYNDICATE_VENUE_ODDS_LOOP_ENABLED` is truthy, and the
measurement comes before the default flips.

MEMORY DISCIPLINE, stated because it is the risk that matters on this service:
the refresh functions RETURN their market list, and this loop drops it on the
floor. Nothing is retained between ticks except two floats. The artifact is
the product; the return value is not.

THE TICK DOES NOT READ THE ARTIFACT. Both refresh functions decide staleness by
reading their own artifact and checking `fetched_at` -- and Kalshi's is 4.4MB
on a keyvalue backend, so calling it every tick purely to be told "cached"
would pull 4.4MB over the network every tick to avoid a fetch. This loop keeps
its own in-memory `last attempted` per venue and only calls when that says the
interval has elapsed. The refresh's own check then acts as a correctness
backstop rather than the primary gate.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable

__all__ = [
    "venue_odds_loop_enabled",
    "start_venue_odds_loop",
    "stop_venue_odds_loop",
]

# How often the loop WAKES. Not how often a venue is refreshed -- each venue's
# own interval decides that. Small enough that a 120s venue interval is not
# rounded up materially, large enough to be free.
_TICK_SECONDS = 20.0

_thread: threading.Thread | None = None
_stop = threading.Event()
_lock = threading.Lock()


def venue_odds_loop_running() -> bool:
    """True when the loop thread is alive in THIS process (not merely enabled) -- or, with
    `SYNDICATE_BOARD_BUILD_KALSHI_SKIP_WHEN_FRESH` on, when the Kalshi artifact the loop writes is fresh.

    Its one caller is `intelligence_state._board_build_kalshi_inline`, which skips the board build's
    inline Kalshi refresh + join when this is True.
    """
    thread = globals().get("_thread")
    if thread is not None and thread.is_alive():
        return True
    age = kalshi_artifact_fresh_age()
    if age is None:
        return False
    print(f"[venue_odds_loop] BOARD_KALSHI_INLINE_SKIP reason=artifact_fresh age_s={int(age)}", flush=True)
    return True


KALSHI_SKIP_WHEN_FRESH_ENV = "SYNDICATE_BOARD_BUILD_KALSHI_SKIP_WHEN_FRESH"
KALSHI_FRESH_SECONDS_ENV = "SYNDICATE_BOARD_BUILD_KALSHI_FRESH_SECONDS"


def kalshi_artifact_fresh_age() -> float | None:
    """The Kalshi markets artifact's age when the switch is on and it is fresh and non-empty, else None.

    Lane `portfolio-monitor` `[2026-12-08]`, default OFF. Under `SYNDICATE_BOARD_BUILD_PROCESS` the board
    build runs in a CHILD while this loop runs in the refresh-worker PARENT, so the in-process thread check
    above is always False there and the build paid the inline refresh every time (fleet 12-08: 0
    KALSHI_INLINE_SKIPPED in refresh-worker.log; ~35 s a build, BUDGET_STOP fetched=60 unattempted=103).
    Gated on the OUTPUT, not the loop: `fetched_at` within `SYNDICATE_BOARD_BUILD_KALSHI_FRESH_SECONDS`
    (default 600, floor 60). A dead parent loop leaves the artifact stale, and the build goes back to inline
    on its own. A BETTING CHANGE: the commit then prices against the loop's latest snapshot instead of a
    partial inline one, so it loads only in a betting-change window.
    """
    if str(os.environ.get(KALSHI_SKIP_WHEN_FRESH_ENV) or "").strip().lower() not in {"1", "true", "yes", "on"}:
        return None
    try:
        from pipeline.kalshi_odds_refresh import _seconds_since, markets_artifact_path
        from syndicate.features.shared.refresh_state_store import read_json_file as _read_state

        state = _read_state(markets_artifact_path()) or {}
        if not isinstance(state, dict):
            return None
        age = _seconds_since(state.get("fetched_at"))
        has_markets = bool(state.get("markets"))
        del state
    except Exception:
        return None
    try:
        max_age = max(60.0, float(str(os.environ.get(KALSHI_FRESH_SECONDS_ENV) or "600").strip()))
    except ValueError:
        max_age = 600.0
    if age is None or age < 0 or age > max_age or not has_markets:
        return None
    return age


def venue_odds_loop_enabled() -> bool:
    """Default OFF. See the module docstring on why this is not the default."""
    raw = (os.environ.get("SYNDICATE_VENUE_ODDS_LOOP_ENABLED") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _env_float(name: str, fallback: float) -> float:
    try:
        parsed = float(str(os.environ.get(name) or "").strip())
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback


def _venues() -> list[tuple[str, Callable[[], Any], Callable[[], float]]]:
    """(name, refresh, interval) per venue, imported lazily.

    LAZY because a venue module that cannot import must not stop the loop --
    or the other venue -- from running. Each entry is built independently and a
    failure is named and skipped, matching how every other optional subsystem
    on this worker degrades.
    """
    out: list[tuple[str, Callable[[], Any], Callable[[], float]]] = []
    try:
        from pipeline.kalshi_odds_refresh import (
            refresh_interval_seconds as kalshi_interval,
            run_kalshi_odds_refresh,
        )

        out.append(("kalshi", run_kalshi_odds_refresh, lambda: float(kalshi_interval())))
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[venue_odds_loop] VENUE_UNAVAILABLE venue=kalshi {type(exc).__name__}: {exc}", flush=True)
    try:
        from pipeline.polymarket_odds_refresh import (
            refresh_interval_seconds as poly_interval,
            run_polymarket_odds_refresh,
        )

        out.append(("polymarket", run_polymarket_odds_refresh, lambda: float(poly_interval())))
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[venue_odds_loop] VENUE_UNAVAILABLE venue=polymarket {type(exc).__name__}: {exc}", flush=True)
    return out


_LAST_KALSHI_COVERAGE_AT = [float("-inf")]


def kalshi_board_coverage_interval_seconds() -> float:
    """How often the Kalshi-vs-board join runs here. 0 disables it.

    Lane `web-restart-healthz` `[2026-10-07]`: the join used to run inside EVERY
    board build (`kalshi_board_join` stage, 10-100 s, after the shortlist), holding
    up the board save. The build ignores its return value, but the join has two
    side effects that MUST keep happening: `_capture_kalshi_quotes` (Kalshi's
    matched prices -> `book_quotes`, the only source of exchange PROP prices) and
    `_record_board_demand` (which series the Kalshi refresh fetches). Default 600 s
    -- at least as often as board builds ran on 10-07 (one per 10-80 min) -- and
    interval-gated because it is O(markets x rows) CPU in the same process.
    """
    raw = str(os.environ.get("SYNDICATE_KALSHI_BOARD_COVERAGE_SECONDS") or "").strip()
    try:
        return max(0.0, float(raw)) if raw else 600.0
    except ValueError:
        return 600.0


_GAME_LINE_MARKETS = ("h2h", "totals", "spreads")
# `wncaab` added 2026-11-04 (lane wncaab-kalshi-pairing): women's college rows
# reach no Layer 2 shortlist (cand=34, every one in the `dead` lane on 11-04), so
# without this the Kalshi join and quote capture never see a women's game.
_GRID_SPORTS = ("mlb", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "nba", "wnba")


def kalshi_join_all_game_lines_enabled() -> bool:
    """`SYNDICATE_KALSHI_JOIN_ALL_GAME_LINES`. ABSENT IS OFF.

    Lane `kalshi-join-all-game-lines` `[2026-10-19]`, design note
    `.syndicate/findings_2026-10-19_kalshi_join_board_scope.md`. The join below runs
    against the published SHORTLIST, so a fixture the shortlist does not carry for a
    market never gets a Kalshi price. Measured by fleet replay: adding every fixture's
    game lines gained +131..+170 matches a day, lost 0, at no measurable join cost,
    and took UEFA to UCL 18 / UEL 18 / UECL 17 of 18 fixtures (from 15 / 11 / 11).
    Off until `_record_board_demand`'s effect (more series demanded) is read on the fleet.
    """
    return str(os.environ.get("SYNDICATE_KALSHI_JOIN_ALL_GAME_LINES") or "").strip().lower() in {"1", "true", "on", "yes"}


def _side_label(raw: Any, home: Any, away: Any) -> str:
    text = str(raw or "").strip()
    if text.lower() == "draw":
        return "draw"
    if text and text == str(home or "").strip():
        return "home"
    if text and text == str(away or "").strip():
        return "away"
    return text.lower()


def _line_or_none(value: Any) -> float | None:
    try:
        text = str(value).strip()
        return float(text) if text not in ("", "None", "nan") else None
    except (TypeError, ValueError):
        return None


def _kalshi_team_totals_on() -> bool:
    try:
        from syndicate.features.shared.kalshi_catalogue import any_team_totals_on as team_totals_on
    except Exception:  # noqa: BLE001
        return False
    return team_totals_on()


ALL_GAME_LINES_SIDE_SPREAD_LINE_ENV = "SYNDICATE_ALL_GAME_LINES_SIDE_SPREAD_LINE"


def all_game_lines_side_spread_line_on() -> bool:
    """Default OFF. Lane `portfolio-monitor` `[2026-12-08]`, lead from fleet-ops-owner 12-07."""
    return str(os.environ.get(ALL_GAME_LINES_SIDE_SPREAD_LINE_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def _side_line(grid_row: dict[str, Any], side: str) -> float | None:
    """The line THIS side of a grid row is priced at.

    A spreads grid row carries ONE `line`, the anchor in the away orientation (`book_grid._anchor_line` negates
    the home leg), so handing it to both sides gave the HOME row the away handicap. The Kalshi join's orientation
    guard then refused those rows as `spread_line_orientation_mismatch` (12-08 census: nba 2,991, ncaab 773,
    wncaab 225 refusals) -- lost coverage, not a wrong price. With `SYNDICATE_ALL_GAME_LINES_SIDE_SPREAD_LINE` on,
    a spreads side reads its own line off the book cells (`layer2_board._side_line_from_cells`, the shortlist's
    rule) and, when the cells cannot answer, the home side takes the negated anchor. Off, every side keeps the
    grid line (byte-identical). Totals, h2h and team totals are untouched: their line is the same for both sides.
    BETTING CHANGE (more Kalshi quotes captured into `book_quotes`, which reprice the live grid): a window item.
    """
    line = _line_or_none(grid_row.get("line"))
    if not all_game_lines_side_spread_line_on() or grid_row.get("market") != "spreads" or side not in {"home", "away"}:
        return line
    try:
        from syndicate.features.shared.layer2_board import _side_line_from_cells

        own = _side_line_from_cells(grid_row, side)
    except Exception:  # noqa: BLE001
        own = None
    if own is not None:
        return own
    if line is None:
        return None
    return -line if side == "home" else line


def all_game_line_rows(day: str) -> list[dict[str, Any]]:
    """One side row per fixture game line (h2h / totals / spreads), every sport. Never raises.

    Non-soccer sports read the precomputed book grid for `day`. Soccer reads every
    league's `game_odds_current.csv` (UEFA included): the grid carries UEFA rows only
    where Kalshi already joined, which is the circularity this exists to break. Rows
    carry exactly the identity fields the join keys on; prices are not used by it.
    """
    out: list[dict[str, Any]] = []
    seen: set[tuple] = set()

    def _add(row: dict[str, Any]) -> None:
        key = (row["sport"], row["event_id"], row["market"], row["line"], row["side"], row["segment"])
        if row["event_id"] and key not in seen:
            seen.add(key)
            out.append(row)

    try:
        from syndicate.features.shared.book_grid_artifact import read_book_grid_artifact

        for sport in _GRID_SPORTS:
            payload = read_book_grid_artifact(sport, day) or {}
            for grid_row in payload.get("rows") or []:
                is_team_total = grid_row.get("market") == "team_totals" and _kalshi_team_totals_on()
                if (grid_row.get("market") not in _GAME_LINE_MARKETS and not is_team_total) or grid_row.get("player_name"):
                    continue
                for side in grid_row.get("sides") or []:
                    side_row = {"sport": sport, "event_id": str(grid_row.get("event_id") or ""),
                                "market": grid_row.get("market"), "line": _side_line(grid_row, str(side)),
                                "segment": grid_row.get("segment") or "full", "side": str(side),
                                "home_team": grid_row.get("home_team"), "away_team": grid_row.get("away_team"),
                                "commence_time": grid_row.get("commence_time")}
                    if is_team_total:
                        # The club IS the bet's identity; without it both clubs' rows collapse to one key.
                        side_row["team"] = grid_row.get("team")
                        if side_row["team"] is None:
                            continue
                        key = (sport, side_row["event_id"], "team_totals", side_row["line"], side_row["side"],
                               side_row["segment"], str(side_row["team"]).lower())
                        if key in seen:
                            continue
                        seen.add(key)
                        out.append(side_row)
                        continue
                    _add(side_row)
    except Exception as exc:
        print(f"[venue_odds_loop] ALL_GAME_LINES_GRID_FAILED {type(exc).__name__}: {exc}", flush=True)
    try:
        from syndicate.features.soccer import sources as soccer_sources

        for league in soccer_sources.LEAGUE_DISPLAY_NAMES:
            for odds in soccer_sources.game_odds_rows(league):
                if odds.get("market") not in _GAME_LINE_MARKETS:
                    continue
                _add({"sport": "soccer", "event_id": str(odds.get("event_id") or ""),
                      "market": odds.get("market"), "line": _line_or_none(odds.get("line")),
                      "segment": "full", "side": _side_label(odds.get("side"), odds.get("home_team"), odds.get("away_team")),
                      "home_team": odds.get("home_team"), "away_team": odds.get("away_team"),
                      "commence_time": odds.get("commence_time")})
    except Exception as exc:
        print(f"[venue_odds_loop] ALL_GAME_LINES_SOCCER_FAILED {type(exc).__name__}: {exc}", flush=True)
    return out


def kalshi_join_rows(shortlist_rows: list[dict[str, Any]], day: str) -> list[dict[str, Any]]:
    """The rows the coverage join runs against: the shortlist, plus (flag ON) every
    fixture game line the shortlist does not already carry. OFF returns the shortlist
    list unchanged."""
    if not kalshi_join_all_game_lines_enabled():
        return shortlist_rows
    have = {
        (str(r.get("event_id") or ""), r.get("market"), _line_or_none(r.get("line")), str(r.get("side") or ""),
         r.get("segment") or "full")
        for r in shortlist_rows
    }
    extra = [
        r for r in all_game_line_rows(day)
        if (r["event_id"], r["market"], r["line"], r["side"], r["segment"]) not in have
    ]
    print(f"[venue_odds_loop] KALSHI_JOIN_ROWS day={day} shortlist={len(shortlist_rows)} all_game_lines_extra={len(extra)}", flush=True)
    return list(shortlist_rows) + extra


def _maybe_kalshi_board_coverage(result: Any) -> None:
    """Join Kalshi's markets to TODAY's published shortlist: coverage line, Kalshi
    quote capture into `book_quotes`, board demand. Never raises."""
    interval = kalshi_board_coverage_interval_seconds()
    now = time.monotonic()
    if interval <= 0 or now - _LAST_KALSHI_COVERAGE_AT[0] < interval:
        return
    try:
        markets = (result or {}).get("markets") if isinstance(result, dict) else None
        if not markets:
            return
        from pipeline.intelligence_state import read_layer2_shortlist
        from pipeline.kalshi_odds_refresh import join_to_board
        from syndicate.features.shared.timezone import central_today_iso

        import datetime as _dt

        today = central_today_iso()
        _LAST_KALSHI_COVERAGE_AT[0] = now
        # Today AND the next two days: the build joined every board date it built,
        # and the next-day joins are where tomorrow's Kalshi prices become the
        # OPENING quotes a CLV grade needs (incl. forward-dated soccer markets).
        base = _dt.date.fromisoformat(today)
        for offset in (0, 1, 2):
            day = (base + _dt.timedelta(days=offset)).isoformat()
            rows = (read_layer2_shortlist(day) or {}).get("rows") or []
            if rows:
                join_to_board(list(markets), kalshi_join_rows(list(rows), day), selected_date=day)
    except Exception as exc:
        print(f"[venue_odds_loop] KALSHI_COVERAGE_FAILED {type(exc).__name__}: {exc}", flush=True)


def _refresh_once(name: str, refresh: Callable[[], Any]) -> None:
    """One venue refresh. Reports, retains nothing, and never raises.

    The result is READ for its status and count and then dropped -- see the
    module docstring on memory. `status` is carried into the log because
    `cached` and `ok` are the two readings that distinguish "this loop is
    doing the work" from "the loop is running and the board build still is".
    """
    started = time.monotonic()
    try:
        result = refresh() or {}
        if name == "kalshi":
            _maybe_kalshi_board_coverage(result)
        status = str(result.get("status") or "?")
        count = result.get("count")
        if count is None:
            markets = result.get("markets")
            count = len(markets) if isinstance(markets, list) else "?"
        reason = result.get("reason")
        print(
            f"[venue_odds_loop] REFRESH venue={name} status={status} count={count}"
            f" elapsed_s={round(time.monotonic() - started, 2)}"
            + (f" reason={reason}" if reason else ""),
            flush=True,
        )
    except Exception as exc:
        # NAMED and swallowed. A venue being unreachable must not end the loop
        # -- the next tick is a free retry, and the previous artifact is left
        # in place by the refresh functions themselves.
        print(
            f"[venue_odds_loop] REFRESH_FAILED venue={name}"
            f" elapsed_s={round(time.monotonic() - started, 2)}"
            f" {type(exc).__name__}: {exc}",
            flush=True,
        )


def _loop() -> None:
    print("[venue_odds_loop] LOOP_START tick_s=%s" % _TICK_SECONDS, flush=True)
    venues = _venues()
    if not venues:
        print("[venue_odds_loop] LOOP_EXIT reason=no_venues_available", flush=True)
        return
    # `-inf` rather than 0 so every venue refreshes on the FIRST tick instead of
    # waiting out an interval it has no reading for. A loop that starts by
    # sleeping is indistinguishable from a loop that did not start.
    last_attempt: dict[str, float] = {name: float("-inf") for name, _, _ in venues}
    while not _stop.is_set():
        now = time.monotonic()
        for name, refresh, interval in venues:
            try:
                due = interval()
            except Exception:
                due = 300.0
            if now - last_attempt[name] < due:
                continue
            # Stamped BEFORE the call, not after: a refresh that takes longer
            # than its own interval must not become a hot loop the moment it
            # returns.
            last_attempt[name] = now
            _refresh_once(name, refresh)
            if _stop.is_set():
                break
        _stop.wait(timeout=_TICK_SECONDS)
    print("[venue_odds_loop] LOOP_STOP", flush=True)


def start_venue_odds_loop() -> bool:
    """Start the loop once. True if this call started it.

    Idempotent under the same lock the stop path uses, because
    `start_intelligence_state_background_loop` is reachable from more than one
    place and two loops hitting one venue would double the request rate while
    reporting normally.
    """
    global _thread
    if not venue_odds_loop_enabled():
        print("[venue_odds_loop] DISABLED set SYNDICATE_VENUE_ODDS_LOOP_ENABLED=1 to enable", flush=True)
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="venue-odds-loop", daemon=True)
        _thread.start()
        return True


def stop_venue_odds_loop(timeout: float = 5.0) -> None:
    """Signal and join. Exists for tests; production runs it as a daemon."""
    global _thread
    with _lock:
        _stop.set()
        thread = _thread
        _thread = None
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout)
