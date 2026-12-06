"""Refresh Kalshi's own prices for the sports series, on a schedule.

THE PIECE THAT MAKES KALSHI A REAL PRICE SOURCE. `kalshi_discovery` answers
"what does Kalshi list" once per boot; this keeps the PRICES current, which is
what a portfolio decision actually needs. A price fetched at boot and reused for
four hours is not a quote, it is a memory.

--------------------------------------------------------------------------
TWO FETCH STRATEGIES, AND IT REPORTS WHICH ONE WORKED
--------------------------------------------------------------------------

The unfiltered listing is 99.5% multi-leg parlay combinations (39,793 of the
first 40,000, measured 2026-08-23) and it TRUNCATES before reaching most single
markets. So paging everything is not viable: it measures the page cap, not the
catalogue.

The obvious fix is to ask for one series at a time. Whether `series_ticker` is
accepted as a query parameter is NOT something I have verified -- and the
failure mode if it is silently ignored is the worst kind: the request succeeds,
returns the unfiltered firehose, and the first page is all parlays, so the
series looks empty. That reads as "Kalshi delisted it" and is wrong.

So the fetch tries the filter and CHECKS whether it was honoured, by looking at
what came back rather than at the status code. `strategy` on the result says
which path produced the data, and a filter that was ignored is reported as
ignored rather than counted as an empty series.

--------------------------------------------------------------------------
KALSHI KEEPS ITS OWN CLOCK
--------------------------------------------------------------------------

This used to run once per board build, ~every 3 minutes, because that is when
the caller happened to call it. That is the wrong owner of the cadence in both
directions: OddsAPI's rate limit is what throttles the board build, and Kalshi
is not OddsAPI -- but Kalshi has its own limit, and an unpaced loop over its
series is what produced the `http_429`s on 2026-08-23.

So the interval is stated here, defaults to hourly, and is enforced against a
PERSISTED stamp rather than a process-local one: a worker restart must not
reset the clock and re-fetch, or the cadence is "hourly, plus once per deploy".

When the interval has not elapsed, this returns the LAST FETCHED MARKETS from
the artifact rather than an empty list. `status` says `cached` so the difference
is visible, but the board still gets prices -- skipping the join for 57 minutes
out of every hour would be a strictly worse board in exchange for nothing.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from collections.abc import Mapping, Sequence
from typing import Any

def default_sports_series() -> tuple[str, ...]:
    """Every series we price: hand-registered PLUS auto-discovered.

    Adding a sport is one registry line, and discovery adds the rest from
    Kalshi's own catalogue. The fetch, the join and the venue scope all read
    this one function, so none of them can drift from the others.
    """
    from syndicate.features.shared.kalshi_catalogue import all_series

    return tuple(sorted(all_series()))


def sports_series() -> tuple[str, ...]:
    """The series to price. Overridable WITHOUT a deploy.

    `discover()` finds new series at runtime, and the useful response is to
    start pricing them -- which should not need a code change, because the
    history a new series accumulates only starts when we first ask for it. A
    dashboard env var costs nothing; a `render.yaml` edit fires `blueprint_sync`
    and rewrites every key on every service (`#284`).
    """
    raw = str(os.environ.get("SYNDICATE_KALSHI_SERIES") or "").strip()
    if not raw:
        return default_sports_series()
    parsed = tuple(part.strip().upper() for part in raw.split(",") if part.strip())
    # An override that parses to nothing is a typo, not an instruction to price
    # nothing. Falling through to an empty tuple would silently stop the feed.
    return parsed or default_sports_series()


def kalshi_odds_enabled() -> bool:
    """Default ON. Read-only price data, no credential, nothing tradeable."""
    raw = os.environ.get("SYNDICATE_KALSHI_ODDS_ENABLED")
    if raw is None:
        return True
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


# TWO MINUTES, not an hour. The hourly default was written when the only
# consumer was a next-day opening line, and it is the wrong number entirely for
# acting on a live game: a rebounds line moves every possession, and a price
# fetched an hour ago is a memory being sent as a limit order.
#
# Affordable now because reads are SIGNED -- the 429s that forced pacing were
# on the anonymous quota. Per-series, so the cost is one call per series per
# interval and the per-tick cap only smooths the burst.
DEFAULT_REFRESH_INTERVAL_SECONDS = 120
# A failed fetch retries sooner than a successful one -- but not immediately.
FAILED_RETRY_SECONDS = 600


def refresh_interval_seconds() -> int:
    """How often to hit Kalshi. Hourly unless told otherwise.

    A bad value falls back to the default rather than to 0. `int("")` raising
    into a bare except that returns 0 would turn a typo into an unpaced loop
    against a venue that rate-limits us -- the failure this gate exists for.
    """
    raw = os.environ.get("SYNDICATE_KALSHI_REFRESH_INTERVAL_SECONDS")
    try:
        parsed = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_REFRESH_INTERVAL_SECONDS
    return parsed if parsed >= 0 else DEFAULT_REFRESH_INTERVAL_SECONDS


def markets_from_state(
    payload: Mapping[str, Any] | None, *, overlay: bool | None = None
) -> list[dict[str, Any]]:
    """Every stored market, merged from the per-series entries.

    `overlay` (default: `SYNDICATE_VENUE_WS_OVERLAY`, absent = off) patches the
    asks of in-play markets with a streamed quote fresher than 20 s
    (`venue_ws_quotes.overlay_kalshi_markets`). The REST tick never reads this
    function, so a streamed price is never written back into the state.

    The artifact stores markets ONCE, under `series[<ticker>]["markets"]`.
    It used to also store the concatenation under `markets`, which doubled a
    document that has a hard 8MB ceiling and took it to 13.3MB -- at which
    point the store refused and the artifact stopped being written entirely.

    Falls back to a legacy top-level `markets` key so a payload written before
    this change still reads, rather than a deploy silently emptying the board.
    """
    if not payload:
        return []
    series = payload.get("series")
    if isinstance(series, Mapping):
        out: list[dict[str, Any]] = []
        for entry in series.values():
            if isinstance(entry, Mapping):
                # Stored rows omit derivable fields (`_compact_market`).
                out.extend(_expand_market(m) for m in entry.get("markets") or [])
        if out:
            return _ws_overlay(out, overlay)
    legacy = payload.get("markets")
    return list(legacy) if isinstance(legacy, list) else []


def _ws_overlay(markets: list[dict[str, Any]], overlay: bool | None) -> list[dict[str, Any]]:
    from syndicate.features.shared import venue_ws_quotes

    if overlay is None:
        overlay = venue_ws_quotes.venue_ws_overlay_enabled()
    if not overlay:
        return markets
    try:
        # `_expand_market` may hand back the stored mapping; copy before patching.
        return venue_ws_quotes.overlay_kalshi_markets([dict(m) for m in markets])
    except Exception as exc:  # a broken overlay must never empty the board
        print(f"[kalshi_odds_refresh] WS_OVERLAY_FAILED {type(exc).__name__}", flush=True)
        return markets


def markets_artifact_path():
    from syndicate.features.shared.refresh_state_store import reports_root

    return reports_root() / "intelligence" / "kalshi_markets.json"


def _seconds_since(stamp: Any) -> float | None:
    if not stamp:
        return None
    try:
        parsed = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return (datetime.now(timezone.utc) - parsed).total_seconds()


def fetch_series_markets(series: str) -> dict[str, Any]:
    """One series' current markets, by whichever strategy actually works.

    Returns `{"markets": [...], "strategy": ..., "reason": ...}` and never
    raises: one series failing must not cost the others their prices.
    """
    from syndicate.features.shared.kalshi_client import (
        KalshiError,
        fetch_series,
        series_from_ticker,
    )

    try:
        report = fetch_series(series)
    except KalshiError as exc:
        return {"markets": [], "strategy": "failed", "reason": str(exc)}

    # A BUDGET STOP IS NOT AN EMPTY BOOK. `fetch_markets` returns a PARTIAL
    # result rather than raising, and the caller below treats an empty
    # successful read as "no open markets" and lets the series go dormant for an
    # hour. Naming it here keeps `read_succeeded` False so a truncated fetch can
    # never blank a series off the board.
    if report.get("budget_exceeded"):
        return {"markets": [], "strategy": "budget", "reason": "request_budget_exhausted"}

    markets = report.get("markets") or []
    # DID THE FILTER ACTUALLY APPLY? Checked against the data, not the status
    # code. If the API ignored `series_ticker` we get the unfiltered firehose,
    # whose first page is parlays -- which would look like an empty series.
    matching = [m for m in markets if series_from_ticker(m.get("ticker")) == series]
    if markets and not matching:
        return {
            "markets": [],
            "strategy": "filter_ignored",
            "reason": f"asked for {series}, got {len(markets)} markets none of which are in it",
            "returned": len(markets),
        }
    return {
        "markets": matching,
        "strategy": "series_filter",
        "truncated": bool(report.get("truncated")),
    }


# RAISED FROM 12, because the cap was doing a job that now has its own tool.
#
# 12 was never a rate limit -- it was the ONLY burst control, chosen so thirty
# HTTP calls could not leave in one second (the 2026-08-23 http_429s). With
# explicit spacing below, the burst is bounded by time rather than by count,
# so the cap can be what it should always have been: how much of the book we
# refresh per tick.
#
# THESE CALLS ARE FREE. Kalshi and Polymarket are direct APIs, unlike OddsAPI
# whose per-call cost is what paces the rest of the board build. So the right
# cadence here is "as often as the venue tolerates", and fresher exchange
# prices are also what lets us lean less on the metered feed over time.
#
# 60 x 150ms = 9 seconds of wall clock per tick, which a worker can absorb.
#
# RAISED TO 150 on 2026-08-25, because the registry grew and the cap became the
# binding constraint on freshness rather than the rate limit. Measured that
# evening: `AUTO_SERIES game_series=204 total_discovered=212` after the soccer
# competitions registered, against 60 slots per 120s tick -- a full sweep took
# roughly SEVEN MINUTES, so a live line could be seven minutes old before it
# was even looked at.
#
# The bound that matters is the RATE, not the count: 150 x 150ms = 22.5s of
# wall clock per tick inside a 120s cadence, still ~6.7 requests/second
# sustained, an order of magnitude under the burst that drew the 429. Dormant
# series cost nothing here -- they are backed off to hourly by
# `DEFAULT_DORMANT_INTERVAL_SECONDS` -- so in practice this is "every live
# series, every tick", which is what the user asked for and what free calls
# make affordable.
DEFAULT_SERIES_PER_TICK = 150

# Minimum gap between two series fetches, in milliseconds.
#
# THE THING THE CAP WAS STANDING IN FOR. `#` 2026-08-23: an unpaced loop put
# thirty requests out in about a second and Kalshi answered http_429. A cap
# fixes that only by accident -- it bounds the COUNT, not the RATE, so raising
# it for freshness would have reintroduced the burst exactly.
#
# 150ms is ~6.7 requests/second sustained, an order of magnitude below the
# burst that drew the 429 and slow enough that a much larger cap stays safe.
DEFAULT_REQUEST_SPACING_MS = 150

# How often a DORMANT series may be re-fetched -- one whose last successful
# read returned zero markets.
#
# THIS IS WHERE THE BUDGET WAS GOING. Measured 2026-08-25T16:41:09Z, all twelve
# slots in a tick went to `KXATTENDMLB`, `KXMLBASGAME`, `KXMVENBASINGLEGAME`,
# `KXNBA1HSPREAD` and friends -- attendance markets, the All-Star game, parlays
# and NBA quarter lines in AUGUST, every one returning zero -- while live
# series sat 39.6 hours stale.
#
# `d58cb0b8c` stopped them monopolising the queue. This stops them CONSUMING it
# at all on most ticks: an out-of-season series is worth checking hourly, not
# every two minutes, and the budget it frees goes to series that have markets.
# The effective per-tick load becomes "the series that are actually live",
# which is what makes a high cadence affordable.
DEFAULT_DORMANT_INTERVAL_SECONDS = 3600

# Markets in the JOIN'S WORKING SET for one tick -- `all_markets`, the list
# handed to `join_to_board`. A CPU budget, NOT an artifact-size bound.
#
# CORRECTED 2026-09-09. This comment used to read "Total markets kept in the
# artifact. The keyvalue store refuses at 8MB ...", and that stopped being true
# the moment `state.pop("markets", None)` removed the only place the merged
# list was persisted. What is written now is `per_series[<t>]["markets"]`, each
# bounded by `MAX_MARKETS_PER_SERIES` and NOTHING bounded by this constant, so
# every durable consumer -- `execute_portfolio`, `portfolio_commit`,
# `kalshi_polymarket_arb`, `venue_quote_adapters`, all via `markets_from_state`
# -- reads a set this number does not describe.
#
# VERIFIED against the mirrored artifact of the 2026-09-08T18:43:02Z tick:
# `markets_from_state` -> 5,450 across 78 series while `state["count"]` (which
# IS `len(all_markets)`) read 3,128. Two different populations under one
# constant, and the stale sentence read as a guarantee about the larger one.
#
# The 8MB refusal is real and is held off by `MAX_MARKETS_PER_SERIES` plus
# `_lean_market`, which are what actually bound the written document. This
# number bounds `join_to_board`'s O(markets x rows) pass instead -- measured at
# 20-26s -- so raising it is a worker-CPU decision, not a storage one.
#
# Trimmed OLDEST-SERIES-FIRST and reported, never silently.
MAX_STORED_MARKETS = 6000

# The slots each SPORT is guaranteed before the rest compete on staleness.
# 6,000 / 300 supports 20 sports, comfortably above the eight this platform
# carries, so the floor can never oversubscribe the budget.
PER_SPORT_FLOOR_MARKETS = 300

# Board-demand samples kept, and how far back they count. Sized so a full slate
# observed within the window survives a run of smaller future-date builds
# between it and the next trim -- which is exactly what overwrote it once.
_DEMAND_SAMPLE_LIMIT = 12
_DEMAND_WINDOW_SECONDS = 6 * 3600
# Board-DATE samples kept, on the same 6h clock. One per build rather than one
# per slate, and a build is ~3 minutes, so 6h is ~120 of them -- sized above
# that so a busy hour cannot evict the forward date the board keeps asking for.
# The trim reads the DISTINCT dates out of this, so the list being long costs
# nothing but a few hundred bytes in the artifact.
_DATE_SAMPLE_LIMIT = 240

# Markets kept per series in the JOIN'S WORKING SET.
#
# MEASURED 2026-08-25T17:53:48Z, the tick after the queue started rotating:
#
#   KEYVALUE_WRITE_REJECTED size_bytes=13315551 max_bytes=8388608
#   WRITE_FAILED ... Shrink the payload rather than raising the ceiling
#   COMPOSITION under=series KXNCAAFSPREAD=2306569 KXNCAAFWINS=645981
#                            KXNCAAFGAME=635691 KXNCAAFAWARD=506778
#
# The artifact stopped being written AT ALL, so the board fell back to the
# last good write. One series -- `KXNCAAFSPREAD`, a spread ladder with every
# rung of every game -- was 2.3MB on its own.
#
# THIS BOUND IS SAFE ONLY BECAUSE CAPTURE MOVED. `venue_daily_odds` records
# every market the venue lists, dated and split per sport, and wrote fine on
# the same tick (`files=23`). So this artifact no longer has to be the record
# of what Kalshi offers -- it is the working set the JOIN prices against, and a
# working set may be bounded where a record may not. That separation is what
# the capture-first layer bought.
MAX_MARKETS_PER_SERIES = 400
# How many capped series `PRECAP_CUT_BY_DATE` names. The count of capped series
# and the total cut are ALWAYS printed, so this bounds the log without letting a
# partial list impersonate a complete one.
MAX_CAP_COST_SERIES = 12

# SPEND THE SAME 400 BETTER. The cap is not the defect; `markets[:400]` is.
#
# The slice is DATE-BLIND, so which rungs survive is whichever order Kalshi
# happened to answer in. RE-MEASURED HERE, on the mirrored production artifact
# of the 2026-09-08T18:41:03Z tick (a parallel lane's 1,967/1,567 was a
# different tick, so this is the number this code was written against):
#
#   KXNCAAFTOTAL  fetched 1577  kept 400 -- ALL of them 2026-09-12
#   listed that tick: 09-10: 19, 09-11: 95, 09-12: 1444, 09-13: 19
#
# So the slice destroyed 114 of 114 rungs of the two NEAREST game dates while
# spending all 400 slots on Saturday, and that ceiling sits UPSTREAM of every
# Kalshi coverage and match-rate number anyone has quoted. It is NOT uniform:
# the other three capped series on that tick were already date-ordered by
# arrival and this rule keeps them byte-identical.
#
# Raising the cap is the wrong fix and the module already refuses it:
# `KEYVALUE_WRITE_REJECTED ... Shrink the payload rather than raising the
# ceiling`. So the budget stays and the SELECTION changes.
#
# `SYNDICATE_KALSHI_PRECAP_DATE_AWARE` -- ABSENT MEANS THE OLD ARBITRARY SLICE.
# This changes which markets production prices against, so it is switchable and
# `PRECAP_SELECT mode=` names which rule ran on every capped tick.
DEFAULT_PRECAP_WINDOW_AHEAD_DAYS = 2
DEFAULT_PRECAP_WINDOW_BACK_DAYS = 1
# Slots a mixed series holds for markets whose GAME DATE cannot be read.
#
# NOT ZERO, AND THAT IS THE WHOLE DECISION. Dropping undated markets was tried
# and reverted (see the note above `_lean_market`'s call site): PLAYER PROPS
# SKIP THE JOIN'S DATE CHECK ENTIRELY, so a prop whose ticker shape does not
# parse is joinable while being undatable, and evicting it would repeat this
# very defect in a new place. `undated=569` appears in the daily book counters
# every tick, so the population is real rather than hypothetical.
#
# 10% of the cap. A series that is ENTIRELY undated -- a futures ladder -- is
# unaffected either way: it has no in-window markets to lose the slots to, so
# it fills all 400 regardless. The reserve only bites on a MIXED series, which
# is exactly the case where a date-first order would otherwise starve the
# unparseable props out of existence.
PRECAP_UNDATED_RESERVE = 40

# THE BOARD'S OWN RUNGS FIRST. `date_aware` fixed WHICH DAY survives the cap;
# it did not fix WHICH RUNG. Inside the window a ladder is still cut in arrival
# order, and one Saturday of NCAAF overfills 400 on its own.
#
# MEASURED 2026-09-11 on production refresh-worker `1e1285a4`:
#
#   PRECAP_SELECT mode=date_aware window=2026-09-10..2026-09-13 cap=400
#     KXNCAAFSPREAD fetched 2541 kept 400 cut 2141 (cut_in_window 2110)
#     KXNCAAFTOTAL  fetched 2008 kept 400 cut 1608 (1,570 of them 09-12)
#   PAPER2_PLAN_WRITTEN date=2026-09-11 venue=kalshi positions=16
#     placeable_committed=0/16 -- all 16 NCAAF Saturday, price_source=aggregator
#
# The Saturday rungs that survived were the first to arrive: `JOIN_EVENTS`
# named `UTUMONT`, `UWGAARST` and `NHCSDST`, FCS games that are not on our board.
#
# REPLAYED over the full live ladders (production's own `fetch_series`,
# 14:44Z) and web's 09-11 shortlist, same 400 per series:
#
#   rule                        16-row contracts   join matched
#   no cap (upper bound)             11/16             152
#   arrival                           0/16               0
#   date_aware (production)           0/16              11
#   board lines first                11/16             152
#
# The other 5 are not the cap's. Kalshi lists every one of those rungs; the
# event resolver does not place the FCS opponent (UC Davis, Howard, Northern
# Colorado) or `MIZZKU`.
#
# THE SIGNAL IS `_record_board_demand`'S, ONE MORE FIELD. The cap runs during
# the REFRESH, before any join, so it cannot see the board. The join records
# the board's game lines into the same state, and the next tick reads them.
# Event resolution, the market vocabulary and spread orientation are the JOIN'S
# OWN functions, imported rather than copied, because a second copy is a
# second place for "which rung is this row's" to drift.
#
# `SYNDICATE_KALSHI_PRECAP_BOARD_LINES` -- ABSENT MEANS TODAY'S RULE, AND ABSENT
# RECORDS NOTHING, so the stored document is byte-identical with it off. Both
# workers run this refresh and write the same working set, so it is set on
# both. `PRECAP_SELECT mode=board_lines` names it on every capped tick.
#
# ADJACENT = one point either side. A board line can move between the build
# that recorded it and the plan that prices it; one rung each side covers a
# half-point move at a cost of two slots per line.
PRECAP_BOARD_LINE_ADJACENT_POINTS = 1.0
# Markets whose rung is chosen by the GAME'S line. A player prop keys on the
# player, not the game, and stays on the date rule.
_BOARD_LINE_MARKETS = frozenset({"spreads", "totals", "h2h"})
# Bounds on what `_record_board_demand` adds to a document measured at 7.0MB
# of an 8MB ceiling (`/api/ops/keyvalue/usage`, 2026-09-11). ~215 bytes a game,
# so the bound is ~100KB; `BOARD_DEMAND line_bytes=` prints the real size.
_BOARD_LINE_EVENT_LIMIT = 400
_BOARD_LINE_PER_KEY_LIMIT = 8


def precap_date_aware_enabled() -> bool:
    """OFF unless set. Absent is the old date-blind `markets[:400]`."""
    raw = os.environ.get("SYNDICATE_KALSHI_PRECAP_DATE_AWARE")
    if raw is None:
        return False
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def precap_board_lines_enabled() -> bool:
    """OFF unless set. Absent is `date_aware`/`arrival` exactly as before."""
    raw = os.environ.get("SYNDICATE_KALSHI_PRECAP_BOARD_LINES")
    if raw is None:
        return False
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def board_line_entries(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """`{event_id: entry}` -- the board's FULL-GAME lines, compact, for the next cap.

    One entry per game: the two clubs and the kickoff, which is what
    `_resolve_event` matches a Kalshi blob against, and per market the lines
    the board carries.

    SPREADS ARE STORED HOME-RELATIVE (`away -3.5` is `home +3.5`). A Kalshi
    spread names a CLUB and a margin, and which club it names decides whether
    it is this row's rung or the opposite bet's. That is the inversion
    `kalshi_board_join` refuses as `spread_line_orientation_mismatch`, so a
    bare magnitude would spend slots on rungs the join cannot use.

    FULL GAME ONLY. A segment row's rung lives in its own series, and
    `segment_for_board_row` and `segment_for_series` speak different
    vocabularies. Matching across them is the join's job (`_segments_agree`),
    not the cap's.
    """
    from syndicate.features.shared.kalshi_board_join import _row_market
    from syndicate.features.shared.kalshi_catalogue import segment_for_board_row

    out: dict[str, dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        event_id = str(row.get("event_id") or "").strip()
        if not event_id or not row.get("home_team") or not row.get("away_team"):
            continue
        if segment_for_board_row(row) != "full":
            continue
        market = _row_market(row)
        if market not in _BOARD_LINE_MARKETS:
            continue
        try:
            line = float(row.get("line"))
        except (TypeError, ValueError):
            # A moneyline has no number; the join keys it at 0.0 as well.
            line = 0.0
        if line != line:  # NaN
            continue
        if market == "spreads":
            side = str(row.get("side") or "").strip().lower()
            if side == "away":
                line = -line
            elif side != "home":
                continue
        entry = out.setdefault(
            event_id,
            {
                "h": row.get("home_team"),
                "a": row.get("away_team"),
                "t": row.get("commence_time"),
                "s": str(row.get("sport") or "").strip().lower(),
                "l": {},
            },
        )
        lines = entry["l"].setdefault(market, [])
        if line not in lines:
            lines.append(line)
    return out


def merge_board_line_demand(
    existing: Mapping[str, Any] | None,
    fresh: Mapping[str, Mapping[str, Any]],
    *,
    now: float,
) -> dict[str, dict[str, Any]]:
    """A UNION over the demand window, per game, bounded. The date samples' rule.

    Builds alternate between the full slate and a smaller forward-date board,
    so last-write-wins would drop a game's lines on every other build. A game
    stays until it is unseen for `_DEMAND_WINDOW_SECONDS`, and a moved line
    keeps its previous value beside the new one, newest last, up to
    `_BOARD_LINE_PER_KEY_LIMIT`.
    """
    merged: dict[str, dict[str, Any]] = {}
    for event_id, entry in (existing or {}).items():
        if not isinstance(entry, Mapping):
            continue
        at = entry.get("at")
        if not isinstance(at, (int, float)) or (now - float(at)) > _DEMAND_WINDOW_SECONDS:
            continue
        merged[str(event_id)] = dict(entry)
    for event_id, entry in fresh.items():
        lines = {
            key: list(values)
            for key, values in ((merged.get(event_id) or {}).get("l") or {}).items()
            if isinstance(values, list)
        }
        for key, values in (entry.get("l") or {}).items():
            carried = [value for value in lines.get(key, []) if value not in values]
            lines[key] = (carried + list(values))[-_BOARD_LINE_PER_KEY_LIMIT:]
        merged[event_id] = {**entry, "l": lines, "at": now}
    if len(merged) > _BOARD_LINE_EVENT_LIMIT:
        newest = sorted(merged.items(), key=lambda item: float(item[1].get("at") or 0.0), reverse=True)
        merged = dict(newest[:_BOARD_LINE_EVENT_LIMIT])
    return merged


def board_line_demand_from_state(state: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    """The recorded board lines still inside the demand window. `{}` on a cold start."""
    if not isinstance(state, Mapping):
        return {}
    raw = state.get("board_line_demand")
    if not isinstance(raw, Mapping):
        return {}
    now = time.time()
    return {
        str(event_id): entry
        for event_id, entry in raw.items()
        if isinstance(entry, Mapping)
        and isinstance(entry.get("at"), (int, float))
        and (now - float(entry["at"])) <= _DEMAND_WINDOW_SECONDS
    }


def board_line_distances(
    markets: Sequence[Mapping[str, Any]],
    demand: Mapping[str, Mapping[str, Any]],
    *,
    code_names: Mapping[str, Mapping[str, str]] | None = None,
    stats: dict[str, int] | None = None,
) -> list[float | None]:
    """How far each rung sits from a line the board carries for ITS game.

    `0.0` is the rung the join would pair with a board row. `None` means no
    demand: the event resolves to none of the board's games, the board has no
    line in that market, the market is not a full-game line, or the join would
    refuse it anyway (`team_side_unresolved`).

    RESOLVED ONCE PER EVENT, AND CLASSIFIED ONLY INSIDE A RESOLVED ONE. Most of
    a Saturday ladder is games we do not carry, and the resolver is the cost.
    Candidate games are the market's own sport: the join passes every sport,
    so this can only be STRICTER than the join, never admit a rung it would not.
    """
    from syndicate.features.shared.kalshi_board_join import (
        _classify,
        _resolve_event,
        _side_for_team,
    )
    from syndicate.features.shared.kalshi_catalogue import (
        GRAMMAR_TEAM_SPREAD,
        segment_for_series,
        sport_for_series,
    )

    out: list[float | None] = [None] * len(markets)
    if not demand:
        return out
    games_by_sport: dict[str, list[dict[str, Any]]] = {}
    resolved: dict[str, Mapping[str, Any]] = {}
    for index, market in enumerate(markets):
        if not isinstance(market, Mapping):
            continue
        parts = str(market.get("ticker") or "").split("-")
        if len(parts) < 3:
            continue
        event = f"{parts[0]}-{parts[1]}"
        resolution = resolved.get(event)
        if resolution is None:
            sport = str(sport_for_series(market.get("series")) or "")
            games = games_by_sport.get(sport)
            if games is None:
                games = [
                    {
                        "event_id": event_id,
                        "home_team": entry.get("h"),
                        "away_team": entry.get("a"),
                        "commence_time": entry.get("t"),
                    }
                    for event_id, entry in demand.items()
                    if str(entry.get("s") or "") in {"", sport}
                ]
                games_by_sport[sport] = games
            resolution = (
                _resolve_event(market, games, code_names) if games else {"status": "no_match"}
            )
            resolved[event] = resolution
        if resolution.get("status") != "ok":
            continue
        verdict = _classify(market)
        if verdict.get("status") != "ok" or not verdict.get("needs_event_identity"):
            continue
        if segment_for_series(verdict.get("series") or market.get("series")) != "full":
            continue
        entry = demand.get(str(resolution.get("event_id") or "")) or {}
        wanted = (entry.get("l") or {}).get(verdict.get("market"))
        if not wanted:
            continue
        strike = 0.0 if verdict.get("line") is None else float(verdict["line"])
        if verdict.get("grammar") == GRAMMAR_TEAM_SPREAD and verdict.get("subject"):
            named = _side_for_team(
                verdict.get("subject"),
                resolution,
                sport=verdict.get("sport") or resolution.get("sport"),
            )
            if named == "home":
                effective = -strike
            elif named == "away":
                effective = strike
            else:
                continue
            out[index] = min(abs(effective - float(value)) for value in wanted)
        else:
            out[index] = min(abs(strike - float(value)) for value in wanted)
    if stats is not None:
        stats["events"] = stats.get("events", 0) + len(resolved)
        stats["events_resolved"] = stats.get("events_resolved", 0) + sum(
            1 for resolution in resolved.values() if resolution.get("status") == "ok"
        )
    return out


def _precap_window_days(name: str, default: int) -> int:
    """A bad value falls back to the default, never to zero.

    `int("")` into a bare except returning 0 would silently narrow the window
    to today alone -- a typo becoming a data-loss policy, which is the shape
    `refresh_interval_seconds` already guards against.
    """
    raw = os.environ.get(name)
    try:
        parsed = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return parsed if parsed >= 0 else default


def board_window_dates(now: datetime | None = None) -> tuple[str, str]:
    """The `YYYY-MM-DD` range a board build can plausibly ask for, inclusive.

    EASTERN, because `game_date_from_ticker` reads Kalshi's own event segment
    and Kalshi dates events in `America/New_York` -- the same reason
    `kalshi_catalogue` localises its start times there. Reading "today" in UTC
    would move the window a day early for every evening slate.

    A day BACK as well as forward: a board can still be serving a game whose ET
    date has rolled over, and the cost of one extra in-window day is that the
    tie-break sorts it last, not that it displaces anything.
    """
    try:
        from zoneinfo import ZoneInfo

        current = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    except Exception:  # noqa: BLE001 -- a missing tzdata must not stop the cut
        current = now or datetime.now(timezone.utc)
    today = current.date()
    back = _precap_window_days(
        "SYNDICATE_KALSHI_PRECAP_WINDOW_BACK_DAYS", DEFAULT_PRECAP_WINDOW_BACK_DAYS
    )
    ahead = _precap_window_days(
        "SYNDICATE_KALSHI_PRECAP_WINDOW_AHEAD_DAYS", DEFAULT_PRECAP_WINDOW_AHEAD_DAYS
    )
    return (
        (today - timedelta(days=back)).isoformat(),
        (today + timedelta(days=ahead)).isoformat(),
    )


# THE SAME FIX, ONE LEVEL UP. `fa6c4c19` made the PER-SERIES cut date-aware and
# `_trim_to_storage_bounds` immediately re-applied the identical date-blind
# slice: both of its passes truncate with `markets[:room]`, i.e. in ARRIVAL
# order, on the set `select_markets_for_cap` had just chosen by date.
#
# MEASURED over 33 refresh-worker ticks 19:01-21:19Z on 2026-09-09: the union of
# two consecutive ticks (~5 min apart) shows ~800 in-window markets discarded
# per tick, and WHICH ones ROTATES -- `KXMLBTOTAL` had 158 of the board's own
# rungs present at 21:09 and gone at both 21:14 and 21:19; `KXMLBGAME` (today's
# moneyline) 30 present at 21:14 and absent either side. The last tick held
# 2,910 of 6,000 slots (48.5%) on games OUTSIDE the window, 193 of them on a
# WNBA slate ten days past. The rotation also thrashes CLV history.
#
# `SYNDICATE_KALSHI_TRIM_DATE_AWARE` -- ABSENT MEANS TODAY'S ARRIVAL ORDER.
# `TRIM_SELECT mode=` names the rule that actually ran on every trimmed tick, so
# `off != on` is a reading rather than an inference.
#
# THE BUDGET IS NOT TOUCHED. `MAX_STORED_MARKETS` and `PER_SPORT_FLOOR_MARKETS`
# are unchanged and the retained COUNT is identical under both modes -- removing
# the 6,000 bound is a ~2.5x worker-CPU change on a join already at 20-26s, and
# that decision is not this one.
DEFAULT_TRIM_UNDATED_RESERVE_PCT = 10


def trim_date_aware_enabled() -> bool:
    """OFF unless set. Absent is today's arrival-order `markets[:room]`."""
    raw = os.environ.get("SYNDICATE_KALSHI_TRIM_DATE_AWARE")
    if raw is None:
        return False
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _trim_undated_reserve(cap: int) -> int:
    """Slots a budget of `cap` holds for markets whose game date cannot be read.

    NOT ZERO, for the reason `PRECAP_UNDATED_RESERVE` gives at length: PLAYER
    PROPS SKIP THE JOIN'S DATE CHECK ENTIRELY, so a prop whose ticker shape does
    not parse is joinable while being undatable, and evicting it would repeat
    this very defect in a new place. The daily book counts `undated=569` every
    tick, so the population is real rather than hypothetical.

    The same 10% the per-series reserve is (40 of 400), expressed as a fraction
    because the storage budget varies per sport and per pass.
    """
    return max(0, int(cap * DEFAULT_TRIM_UNDATED_RESERVE_PCT / 100))


def board_dates_from_state(state: Mapping[str, Any] | None) -> list[str]:
    """The dates the BOARD actually built for, freshest window only.

    THE WHOLE DESIGN PROBLEM OF THIS FIX. The trim runs during the REFRESH,
    before any join, so it cannot ask the board what date it is serving --
    exactly the blocker `_record_board_demand` already solved for sport demand,
    and solved the same way: the join is the only place that sees the board and
    the catalogue in one breath, so it WRITES what it saw and the next trim
    reads it.

    NEVER INFERRED FROM `today`. `selected_date` can be FORWARD -- a board built
    on a Friday for Saturday's slate -- and its day is counted in CENTRAL, so a
    trim that assumed "today" in any zone would discard the very slate the board
    was about to price. It reads the recorded dates or it falls back to the
    per-series window, and it never guesses in between.
    """
    if not isinstance(state, Mapping):
        return []
    now = time.time()
    seen: set[str] = set()
    for sample in state.get("board_date_samples") or []:
        if not isinstance(sample, Mapping):
            continue
        at = sample.get("at")
        if not isinstance(at, (int, float)) or (now - float(at)) > _DEMAND_WINDOW_SECONDS:
            continue
        day = str(sample.get("date") or "").strip()[:10]
        if len(day) == 10 and day[4] == "-" and day[7] == "-":
            seen.add(day)
    return sorted(seen)


def trim_windows(
    board_dates: Sequence[str],
    sports: Sequence[str],
    *,
    now: datetime | None = None,
) -> tuple[tuple[str, str], dict[str, str]]:
    """`((start, default_end), {sport: end})` -- the join's OWN admission rule.

    PER SPORT, because that is what `kalshi_board_join._date_verdict` does. It
    admits a market whose game date EQUALS the slate date, plus -- for the
    sports on `SYNDICATE_KALSHI_FORWARD_DATE_SPORTS` -- anything inside that
    sport's `_FORWARD_HORIZON_DAYS` horizon. A single flat window would either
    strand soccer's +14 fixtures outside it (a coverage regression in the change
    meant to fix coverage) or drag every sport's far-dated catalogue inside it,
    which is the 2,910-of-6,000 reading this fix exists to remove.

    The horizon table is IMPORTED, never copied. A second copy of a number the
    join owns is a copy that goes stale silently, and this file has already paid
    for one of those today.

    START is the EARLIEST board date, with no day of slack: `_date_verdict`
    returns `wrong_date` for any market dated before the slate, so a market
    older than the earliest board date provably cannot join and a back-day would
    spend relevance on markets that cannot be used. They are not destroyed --
    they sort into the `past` bucket and still take free slots.

    NO RECORDED DATES -> `board_window_dates()`, the per-series window. Cold
    start, or a worker whose board has not joined in six hours; the fallback is
    wider than the truth, which is the safe direction.
    """
    days: dict[str, int] = {}
    forward: frozenset[str] = frozenset()
    try:
        from syndicate.features.shared.kalshi_board_join import (
            _FORWARD_HORIZON_DAYS,
            _forward_date_sports,
        )

        days = dict(_FORWARD_HORIZON_DAYS)
        forward = _forward_date_sports()
    except Exception:  # noqa: BLE001 -- an unreadable horizon must not stop the trim
        days, forward = {}, frozenset()

    valid = sorted({str(d)[:10] for d in board_dates if str(d or "").strip()})
    if valid:
        start, anchor = valid[0], valid[-1]
    else:
        start, anchor = board_window_dates(now)

    per_sport: dict[str, str] = {}
    for sport in sports:
        horizon = days.get(str(sport or "").strip().lower(), 0)
        if not horizon or str(sport or "").strip().lower() not in forward:
            per_sport[sport] = anchor
            continue
        try:
            per_sport[sport] = (
                datetime.strptime(anchor, "%Y-%m-%d").date() + timedelta(days=horizon)
            ).isoformat()
        except ValueError:
            per_sport[sport] = anchor
    return (start, anchor), per_sport


def select_by_relevance(
    candidates: Sequence[int],
    cap: int,
    dates: Sequence[str | None],
    in_window: Sequence[bool],
    *,
    window_end: Sequence[str] | str,
    undated_reserve: int,
) -> set[int]:
    """THE ONE ORDERING RULE. Which of `candidates` survive a budget of `cap`.

    EXTRACTED so the per-series cap and the global storage trim cannot drift
    apart. They ran the same defect twice -- `markets[:400]` and `markets[:room]`
    -- and a second hand-written copy of this ordering would be a third place
    for it to come back.

    `candidates` are indices into `dates`/`in_window`; the caller decides what
    the window IS (per sport, if it wants -- `window_end` may be a per-index
    sequence) and this decides only the order. Returns a SET, so the caller
    emits in its own order rather than in priority order.

    ORDER OF PREFERENCE, most board-relevant first:

      1. a reserved minority for UNDATED markets
      2. dated INSIDE the board window, nearest date first
      3. the remaining undated
      4. dated outside it -- nearest FUTURE first, then the recent past
    """
    idxs = list(candidates)
    if cap >= len(idxs):
        return set(idxs)
    if cap <= 0:
        return set()

    def _end_for(i: int) -> str:
        return window_end if isinstance(window_end, str) else window_end[i]

    inside: list[int] = []
    undated: list[int] = []
    future: list[int] = []
    past: list[int] = []
    for i in idxs:
        if dates[i] is None:
            undated.append(i)
        elif in_window[i]:
            inside.append(i)
        elif dates[i] > _end_for(i):
            future.append(i)
        else:
            past.append(i)
    inside.sort(key=lambda i: (dates[i], i))
    future.sort(key=lambda i: (dates[i], i))
    past.sort(key=lambda i: (dates[i], i), reverse=True)
    reserve = min(len(undated), max(0, undated_reserve))
    priority = undated[:reserve] + inside + undated[reserve:] + future + past
    return set(priority[:cap])


def relevance_counters(
    kept: set[int],
    cut: set[int],
    in_window: Sequence[bool],
    dates: Sequence[str | None],
) -> dict[str, int]:
    """The counter shape both stages report, so the two lines are comparable.

    `cut_in_window` is the number that matters: rungs the join could have priced
    and now cannot. `kept`/`cut` are the budget, and `*_undated` says whether
    the reserve held.
    """
    out = {"kept": len(kept), "cut": len(cut)}
    for label, group in (("kept", kept), ("cut", cut)):
        out[f"{label}_in_window"] = sum(1 for i in group if in_window[i])
        out[f"{label}_undated"] = sum(1 for i in group if dates[i] is None)
    return out


def select_markets_for_cap(
    markets: Sequence[Mapping[str, Any]],
    cap: int,
    window: tuple[str, str],
    *,
    date_aware: bool,
    line_distance: Sequence[float | None] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Choose which `cap` markets survive. Returns `(kept, cut, counters)`.

    SAME BUDGET, DIFFERENT SELECTION. `len(kept)` is `min(len(markets), cap)`
    under both modes -- the payload cannot grow, which is the constraint the
    keyvalue refusal imposes -- and under the cap the input is returned
    unchanged in both.

    ORDER OF PREFERENCE when capping, most board-relevant first:

      1. a reserved minority for UNDATED markets (see `PRECAP_UNDATED_RESERVE`)
      2. dated INSIDE the board window, nearest date first
      3. the remaining undated
      4. dated outside it -- nearest FUTURE first, then the recent past

    `line_distance` (see `board_line_distances`, aligned with `markets`) puts
    two tiers IN FRONT of that order: the rungs AT a board line, nearest date
    first, then those within `PRECAP_BOARD_LINE_ADJACENT_POINTS`, nearest
    first. The rest of the budget is filled by the rule above, or by arrival
    order when `date_aware` is off. `None` returns exactly what it always did
    and adds no counters.

    The kept set is emitted in the INPUT'S OWN ORDER, not in priority order.
    Nothing downstream should depend on market order, and a selection change
    that also reorders makes an unrelated regression impossible to attribute.
    """
    from syndicate.features.shared.kalshi_catalogue import game_date_from_ticker

    rows = list(markets)
    start, end = window
    dates = [game_date_from_ticker((m or {}).get("ticker")) for m in rows]
    in_window = [d is not None and start <= d <= end for d in dates]

    first: list[int] = []
    if len(rows) > cap and line_distance is not None:
        at_line = sorted(
            (i for i in range(len(rows)) if line_distance[i] == 0),
            key=lambda i: (dates[i] or "", i),
        )
        adjacent = sorted(
            (
                i
                for i in range(len(rows))
                if line_distance[i] is not None
                and 0 < line_distance[i] <= PRECAP_BOARD_LINE_ADJACENT_POINTS
            ),
            key=lambda i: (line_distance[i], dates[i] or "", i),
        )
        first = (at_line + adjacent)[:cap]
    first_set = set(first)
    rest = [i for i in range(len(rows)) if i not in first_set]
    room = cap - len(first)

    if len(rows) <= cap:
        keep_index = set(range(len(rows)))
    elif not date_aware:
        keep_index = first_set | set(rest[:room])
    else:
        keep_index = first_set | select_by_relevance(
            rest,
            room,
            dates,
            in_window,
            window_end=end,
            undated_reserve=PRECAP_UNDATED_RESERVE,
        )

    cut_index = set(range(len(rows))) - keep_index
    kept = [rows[i] for i in range(len(rows)) if i in keep_index]
    cut = [rows[i] for i in range(len(rows)) if i not in keep_index]
    counters = {"fetched": len(rows), **relevance_counters(keep_index, cut_index, in_window, dates)}
    if line_distance is not None:
        # WHAT THE BOARD ASKED FOR, AND WHAT THE BUDGET COST IT. `cut_at_line`
        # is the number to watch: a rung the join would have priced and now
        # cannot. It is zero unless one series' at-line rungs alone exceed `cap`.
        at = {i for i in range(len(rows)) if line_distance[i] == 0}
        near = {
            i
            for i in range(len(rows))
            if line_distance[i] is not None
            and 0 < line_distance[i] <= PRECAP_BOARD_LINE_ADJACENT_POINTS
        }
        counters["demand_rungs"] = sum(1 for d in line_distance if d is not None)
        counters["kept_at_line"] = len(at & keep_index)
        counters["cut_at_line"] = len(at & cut_index)
        counters["kept_adjacent"] = len(near & keep_index)
    return kept, cut, counters


def request_spacing_seconds() -> float:
    """Seconds to wait between two series fetches. Never negative."""
    raw = os.environ.get("SYNDICATE_KALSHI_REQUEST_SPACING_MS")
    try:
        parsed = float(str(raw).strip())
    except (TypeError, ValueError):
        parsed = float(DEFAULT_REQUEST_SPACING_MS)
    if parsed != parsed or parsed < 0:
        # A bad value must not become an UNPACED loop -- that is the failure
        # this exists to prevent, so it falls back rather than to zero.
        parsed = float(DEFAULT_REQUEST_SPACING_MS)
    return parsed / 1000.0


def dormant_interval_seconds() -> int:
    """How often a series whose last read returned nothing may be re-checked."""
    raw = os.environ.get("SYNDICATE_KALSHI_DORMANT_INTERVAL_SECONDS")
    try:
        parsed = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_DORMANT_INTERVAL_SECONDS
    return parsed if parsed >= 0 else DEFAULT_DORMANT_INTERVAL_SECONDS


DEFAULT_REFRESH_BUDGET_SECONDS = 30
# Discovery's slice of a tick. Small on purpose: it is a catalogue refresh, and
# the prices are what the board reads.
DISCOVERY_BUDGET_SECONDS = 5.0


def refresh_budget_seconds() -> float:
    """AGGREGATE wall-clock this refresh may spend on venue requests. 0 = off.

    SIZED FROM MEASUREMENT, not picked (2026-09-02, lane
    `kalshi-discovery-deadline`). A COLD tick -- every series due, so
    `series_per_tick()` = 150 of them -- cost **50.1s** with spacing forced to
    0, and ~72s at the default 150ms spacing. Nothing measured that, and
    `max_pages` cannot: it bounds ONE call's paging, and this loop makes 150
    calls.

    30s admits roughly 30 / (0.24s request + 0.15s spacing) ~= 77 series, so a
    cold start DRAINS OVER ~2 TICKS instead of blocking one board build for a
    minute-plus, and a warm tick (a handful of series due) never approaches it.
    Raise it deliberately against those numbers; do not raise it because a tick
    got truncated once -- truncation here is the design working.
    """
    raw = os.environ.get("SYNDICATE_KALSHI_REFRESH_BUDGET_SECONDS")
    if raw is None or not str(raw).strip():
        return float(DEFAULT_REFRESH_BUDGET_SECONDS)
    try:
        parsed = float(str(raw).strip())
    except (TypeError, ValueError):
        return float(DEFAULT_REFRESH_BUDGET_SECONDS)
    return parsed if parsed >= 0 else float(DEFAULT_REFRESH_BUDGET_SECONDS)


def series_per_tick() -> int:
    """How many series may be fetched in ONE call to this function.

    NOT a rate limit and not the cadence -- `refresh_interval_seconds` is the
    cadence, per series. This only stops thirty HTTP calls leaving in one
    second, which is what produced the 2026-08-23 `http_429`s. The board build
    runs every ~2 minutes, so a due queue of any realistic size still drains
    inside one interval; this just spreads it out.
    """
    raw = os.environ.get("SYNDICATE_KALSHI_SERIES_PER_TICK")
    try:
        parsed = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_SERIES_PER_TICK
    return parsed if parsed > 0 else DEFAULT_SERIES_PER_TICK


def hot_refresh_interval_seconds() -> int:
    """How often a HOT series may be re-fetched. Much shorter than the rest.

    A series carrying real money is not the same kind of thing as one of the
    142 game-line series we have never priced, and giving them one clock is
    what produced ~26-minute-old quotes on the only markets that mattered.
    """
    raw = (os.environ.get("SYNDICATE_KALSHI_HOT_REFRESH_SECONDS") or "").strip()
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        return 30
    return parsed if parsed > 0 else 30


def hot_series() -> set[str]:
    """Series we have MONEY or a POSITION in, and must not price off a stale quote.

    THE ECONOMY PROBLEM, measured 2026-08-24: 155 series against a cap of 12 a
    tick means ~13 ticks to sweep, so any given quote can be ~26 minutes old.
    That is harmless for a series nobody is trading and unacceptable for one
    with a resting order against it -- and the old queue could not tell them
    apart, because it ordered by AGE alone.

    Derived from the LEDGER rather than configured, so it follows the money
    automatically: a series stops being hot when its order stops being open,
    with no list for anyone to update. `SYNDICATE_KALSHI_HOT_SERIES` adds to it
    for a series we want watched before we have traded it.

    Fails to the EMPTY SET, never to an exception: a hot list we cannot compute
    must degrade to the ordinary schedule, not stop the refresh.
    """
    found: set[str] = set()

    extra = (os.environ.get("SYNDICATE_KALSHI_HOT_SERIES") or "").strip()
    for token in extra.replace(",", " ").split():
        if token:
            found.add(token.strip().upper())

    try:
        from syndicate.features.shared.execution_ledger import (
            STATUS_FILLED,
            STATUS_SUBMITTED,
            _load,
        )
        from syndicate.features.shared.kalshi_client import series_from_ticker

        for order in (_load().get("orders") or []):
            # OPEN means the venue may still act on it, or we hold it and it is
            # not yet graded. A rejected or failed order is not money at risk.
            if str(order.get("status") or "") not in {STATUS_SUBMITTED, STATUS_FILLED}:
                continue
            if order.get("outcome"):
                # Already graded -- the price no longer decides anything.
                continue
            series = series_from_ticker(order.get("venue_ticker"))
            if series:
                found.add(str(series).strip().upper())
    except Exception as exc:
        print(
            f"[kalshi_odds] HOT_SERIES_UNAVAILABLE {type(exc).__name__}: {exc}",
            flush=True,
        )

    return found


def _is_dormant(entry: Mapping[str, Any]) -> bool:
    """Did this series' last successful read return nothing?

    `count` is stamped on every successful read, including an empty one, so
    `count == 0` is a POSITIVE statement ("we asked and there was nothing")
    rather than an absence. A series never fetched has no `count` and is NOT
    dormant -- it is unknown, and unknown must be asked at the normal cadence
    or a new series would wait an hour to be seen for the first time.
    """
    count = entry.get("count")
    return isinstance(count, int) and count == 0


def _due_series(
    state: dict[str, Any],
    wanted: tuple[str, ...],
    interval: int,
    *,
    dormant_interval: int | None = None,
) -> list[str]:
    """Which series have not been fetched within `interval`, oldest first.

    PER SERIES, which is the whole economy of this design. A single whole-fetch
    clock means the cost of adding a sport is a bigger burst on the same
    schedule; a per-series clock means the cost is exactly one more call per
    interval, and the per-tick cap decides only how bursty that is.

    Oldest first so a series that has been waiting cannot be starved by one that
    was just added -- with a cap and no ordering, the alphabetically-first N
    would refresh forever and the rest never would.
    """
    per_series = state.get("series") or {}
    due: list[tuple[float, str]] = []
    for series in wanted:
        entry = per_series.get(series) or {}
        age = _seconds_since(entry.get("fetched_at"))
        # A DORMANT SERIES WAITS LONGER. Its last successful read returned
        # nothing, so re-asking every two minutes spends the tick budget to
        # confirm that August still has no NBA quarter lines. Hourly is enough,
        # and the budget it frees goes to series that have markets -- which is
        # what makes a high cadence affordable on a free API.
        due_after = interval
        if dormant_interval is not None and _is_dormant(entry):
            due_after = max(interval, dormant_interval)
        if age is None:
            # Never fetched. Sorts ahead of everything -- a series with no
            # prices at all is worth more than a refresh of one that has them.
            due.append((float("inf"), series))
        elif age >= due_after:
            due.append((age, series))
    due.sort(key=lambda item: -item[0])
    return [series for _age, series in due]


def _backing_off(entry: Mapping[str, Any], interval: int) -> bool:
    """Did this series' LAST ATTEMPT fail, recently enough to wait?

    A failure is `attempted_at` moving without `fetched_at` moving with it --
    the two stamps are equal on success, so "the last attempt failed" is exactly
    "they disagree". Stated this way rather than as a chain of conditions
    because the chain it replaced was unreadable and I could not convince myself
    it was right.

    Failures back off on their own shorter clock. Ungated, a series that is
    403ing or rate-limiting us is retried every board build -- every ~2 minutes
    -- which is how the 2026-08-23 429s happened.
    """
    attempted = entry.get("attempted_at")
    if not attempted or attempted == entry.get("fetched_at"):
        return False
    since = _seconds_since(attempted)
    return since is not None and since < min(interval, FAILED_RETRY_SECONDS)


# Discovery has run in THIS process. Module-level because `_DISCOVERED` is
# module-level: registration does not cross the process boundary, and that is
# exactly the bug this exists to fix.
_DISCOVERY_DONE = False


def _unregistered_sport_series(
    titles: Mapping[str, Any],
    props: Mapping[str, Any],
    games: Mapping[str, Any],
) -> list[dict[str, str]]:
    """Series whose ticker names a sport we model but which nothing registered.

    The work list for coverage we do not even ATTEMPT. Bounded and sorted so
    the line stays readable; the count rides on the result so a truncated
    sample cannot read as the whole gap.
    """
    from syndicate.features.shared.kalshi_catalogue import (
        SERIES_OUT_OF_SCOPE,
        sport_for_ticker,
    )

    registered = {str(k).upper() for k in props} | {str(k).upper() for k in games}
    out: list[dict[str, str]] = []
    for ticker, title in (titles or {}).items():
        key = str(ticker or "").strip().upper()
        if not key or key in registered or key in SERIES_OUT_OF_SCOPE:
            continue
        sport = sport_for_ticker(key)
        if not sport:
            continue
        out.append({"series": key, "sport": sport, "title": str(title or "")[:60]})
    out.sort(key=lambda row: (row["sport"], row["series"]))
    return out


def ensure_series_discovered(*, force: bool = False) -> dict[str, Any]:
    """Register every series Kalshi lists that we can price, IN THIS PROCESS.

    THE BUG THIS FIXES, measured 2026-08-24T01:35:57Z:

        BOARD_JOIN kalshi_markets=203 board_rows=513 matched=0
          reasons={'market_is_for_another_date': 67, 'no_matching_board_row': 136}

    203 markets from SEVEN hand-registered series, and not one game line among
    them -- no `game_lines_disabled` in the refusals at all, on a build where
    the flag was on. Discovery had run, found football and NBA and registered
    thirteen series... on live-odds-worker, which does not do the join. The
    join runs here, on refresh-worker, where `_DISCOVERED` was empty.

    `register_discovered` writes to a module-level dict, so a boot-time call in
    one worker is invisible to the other. Putting discovery in the REFRESH
    rather than in a worker's boot means any process that prices Kalshi gets
    the same series list, which is what `default_sports_series`'s docstring
    already promised: "The fetch, the join and the venue scope all read this
    one function, so none of them can drift."

    Once per process. The catalogue is 13,389 series and changes on the order
    of days, so re-reading it every two minutes would be a lot of bytes to
    re-learn the same thing -- and a failure here must never take down a
    refresh that can still run on the hand-registered series.
    """
    global _DISCOVERY_DONE
    if _DISCOVERY_DONE and not force:
        return {"status": "skipped", "reason": "already_discovered"}

    try:
        from syndicate.features.shared.kalshi_catalogue import (
            auto_game_series_from_catalogue,
            auto_series_from_catalogue,
            register_discovered,
        )
        from syndicate.features.shared.kalshi_client import discover_series

        report = discover_series()
        if report.get("status") != "ok":
            # NOT marked done: a failed catalogue read must be retried, or one
            # 429 at boot leaves the process pricing seven series forever.
            return {"status": "error", "reason": str(report.get("errors") or "catalogue_unavailable")}

        titles = report.get("titles") or {}
        props = auto_series_from_catalogue(titles)
        games = auto_game_series_from_catalogue(titles)
        added_props = register_discovered(props)
        added_games = register_discovered(games)
        _DISCOVERY_DONE = True

        # WHAT THE CATALOGUE LISTS AND WE NEVER FETCH.
        #
        # Registration is the FIRST gate: a series that does not register is
        # never added to `sports_series()`, never fetched, and therefore
        # invisible to every counter downstream -- it cannot appear in
        # `unreadable_title`, in `BOARD_JOIN` reasons, or anywhere else. The
        # only symptom is a board row that never gets a price, which reads as
        # "Kalshi does not offer this".
        #
        # That is exactly how `KXMLBGAME` hid: its title is "Professional
        # Baseball Game", `_GAME_CORE` had no entry for the bare word "game",
        # and the moneyline -- the single most valuable market on the venue --
        # was unreachable across every sport until a user found a live market
        # the diagnostics said did not exist.
        #
        # MEASURED 2026-08-25: `KXMLBTOTAL` appears NOWHERE in the logs, while
        # `KXWNBATOTAL` fetches 45 markets. A board row for `totals over 7.5`
        # on an MLB game therefore has no Kalshi market to join to, and the
        # order fails `no_live_price` -- which is what every Kalshi order today
        # did.
        #
        # So: name the sport-token series the catalogue carries that we did NOT
        # register, with their titles, so the next grammar is written from
        # Kalshi's own words rather than from a guess about them.
        unregistered = _unregistered_sport_series(titles, props, games)
        if unregistered:
            print(
                "[kalshi_odds] SERIES_UNREGISTERED"
                f" n={len(unregistered)}"
                f" sample={unregistered[:14]}",
                flush=True,
            )

        return {
            "status": "ok",
            "catalogue": int(report.get("count") or 0),
            "prop_series": len(props),
            "game_series": len(games),
            "added": len(added_props.get("added") or {}) + len(added_games.get("added") or {}),
            "unregistered": len(unregistered),
        }
    except Exception as exc:
        return {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}


def _sport_slot_caps(
    sports: list[str],
    demand: Mapping[str, int] | None,
) -> dict[str, int] | None:
    """How many of `MAX_STORED_MARKETS` each sport may take, by BOARD DEMAND.

    A FLAT FLOOR IS THE WRONG SHAPE, and this is the failure the flat one could
    not see. Measured 2026-08-27 during NCAAF opening week, with the floor
    already live:

        kept_by_sport={mlb: 648, nba: 6, ncaaf: 1896, nfl: 2083, soccer: 1067, wnba: 300}
        board demand  ={mlb: 400, soccer: 400, wnba: 400, nfl: 88, ncaaf: 42}

    ~4,000 of 6,000 slots held markets for 130 board rows while 1,200 rows
    shared the rest, because Kalshi's far-dated football catalogue is FRESH and
    staleness ordering rewards that. `BOARD_JOIN matched` fell 210 -> 5 under
    the pure-staleness trim that preceded the floor, and the floor recovered it
    only to 13-24. Freshness is not relevance: a market for a game three weeks
    out is perfectly fresh and cannot be joined to today's board.

    THE FLOOR SURVIVES AS A MINIMUM, deliberately. Demand is measured from the
    LAST join, so a sport whose slate opens between cycles has demand 0 and
    would otherwise be locked out of the working set that would let it be
    joined at all -- a self-fulfilling zero. The floor is what stops that.

    Returns None when there is no demand signal, which keeps the caller on the
    flat-floor path rather than inventing a distribution from nothing.
    """
    totals = {
        sport: int(count)
        for sport, count in (demand or {}).items()
        if isinstance(count, (int, float)) and int(count) > 0
    }
    if not totals or not sports:
        return None

    floor_total = min(len(sports) * PER_SPORT_FLOOR_MARKETS, MAX_STORED_MARKETS)
    remaining = max(0, MAX_STORED_MARKETS - floor_total)
    demand_total = sum(totals.get(sport, 0) for sport in sports)

    caps: dict[str, int] = {}
    for sport in sports:
        share = 0
        if demand_total > 0:
            share = int(remaining * (totals.get(sport, 0) / demand_total))
        caps[sport] = min(PER_SPORT_FLOOR_MARKETS, MAX_STORED_MARKETS) + share
    return caps


def _trim_to_storage_bounds(
    per_series_markets: list[tuple[float, str, list[dict[str, Any]]]],
    demand: Mapping[str, int] | None = None,
    *,
    board_dates: Sequence[str] | None = None,
    date_aware: bool = False,
    counters: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], int, dict[str, int]]:
    """Fit the working set into `MAX_STORED_MARKETS`, guaranteeing each sport a floor.

    EXTRACTED SO IT CAN BE TESTED. It was inline in a 200-line function, and the
    first test written against it had to `skip` -- a green test that proves
    nothing, which is the failure this module's own comments keep naming.

    STALENESS IS THE RIGHT ORDER AND THE WRONG BUDGET. Freshest-first is what
    the trim always claimed, and it is correct for choosing WITHIN a sport. It
    is wrong ACROSS sports: MLB carries 14 registered series, so on volume alone
    it can fill all 6,000 slots and every soccer market falls off -- not because
    it is stale, but because it queued behind a bigger sport.

    MEASURED 2026-08-27: kalshi served 173 soccer quotes at 15:0xZ
    (`h2h_keyed_by_team:149`) and ZERO an hour later
    (`no_kalshi_market_classified_to_this_sport`) while its MLB set was 2,189
    keys. `selected_by_sport['soccer']` carried no kalshi entry at all, and a
    board cannot price a venue that appears and disappears.

    THE FLOOR IS A GUARANTEE, NEVER A RESERVATION. A sport with fewer markets
    than the floor takes what it has and the unused slots go to whoever else
    wants them -- holding them empty would trade one sport's starvation for
    everyone's.

    STALENESS IS ALSO THE WRONG SELECTOR INSIDE A BUDGET, which is what
    `date_aware=True` fixes. Both passes truncated with `markets[:room]` -- the
    ARRIVAL order Kalshi answered in -- so the global trim re-applied exactly the
    date-blind slice `select_markets_for_cap` had just removed one level down.
    See `SYNDICATE_KALSHI_TRIM_DATE_AWARE` for the measurement. `board_dates`
    is the board's OWN window, plumbed down from the last join rather than
    guessed from `today`; absent, it falls back to `board_window_dates()`.

    SAME BUDGET EITHER WAY. `len(markets)` is identical under both modes -- the
    caps, the floor and `MAX_STORED_MARKETS` are untouched and only the choice
    of which markets fill them changes. `counters`, if given, is filled with the
    kept/cut split and how many of the CUT were in the board's window.

    Returns `(markets, trimmed, kept_by_sport)`; the caller reports all three.
    """
    from syndicate.features.shared.kalshi_catalogue import sport_for_series

    if date_aware:
        return _trim_by_relevance(
            per_series_markets,
            demand,
            board_dates=board_dates,
            counters=counters,
        )

    ordered = sorted(per_series_markets, key=lambda item: item[0])
    all_markets: list[dict[str, Any]] = []
    kept_by_sport: dict[str, int] = {}
    trimmed = 0
    remainder: list[tuple[str, list[dict[str, Any]]]] = []

    sport_of = {
        series: (str(sport_for_series(series) or "").strip().lower() or "unmapped")
        for _age, series, _m in ordered
    }
    caps = _sport_slot_caps(sorted(set(sport_of.values())), demand)

    for _age, series, markets in ordered:
        sport = sport_of[series]
        held = kept_by_sport.get(sport, 0)
        # DEMAND-WEIGHTED when the last join told us what the board asks for,
        # flat floor when it did not. Either way the FLOOR is the minimum, so a
        # sport whose slate opens between cycles is never locked out.
        allowance = caps.get(sport, PER_SPORT_FLOOR_MARKETS) if caps else PER_SPORT_FLOOR_MARKETS
        room = min(
            max(0, allowance - held),
            max(0, MAX_STORED_MARKETS - len(all_markets)),
        )
        take = markets[:room] if room else []
        if take:
            all_markets.extend(take)
            kept_by_sport[sport] = held + len(take)
        if len(take) < len(markets):
            # Whatever the floor did not take is still eligible below, in the
            # same staleness order -- never dropped here. The SPORT is carried
            # through rather than re-derived, so the second pass can keep the
            # tally honest without calling `sport_for_series` twice per series.
            remainder.append((sport, markets[len(take):]))

    for sport, markets in remainder:
        if len(all_markets) >= MAX_STORED_MARKETS:
            trimmed += len(markets)
            continue
        room = MAX_STORED_MARKETS - len(all_markets)
        if len(markets) > room:
            trimmed += len(markets) - room
            markets = markets[:room]
        all_markets.extend(markets)
        # COUNTED HERE TOO, and this is a bug fix rather than a nicety. The
        # first cut updated the tally only in the FLOOR pass, so production
        # printed `kept=6000 ... kept_by_sport={...}` summing to 1,506 -- a
        # reader had every reason to think 4,494 markets had vanished. A
        # breakdown that does not reconcile with its own total is the
        # "count that looks like coverage" failure this file keeps naming,
        # and it was in the line written to prove the floor worked.
        kept_by_sport[sport] = kept_by_sport.get(sport, 0) + len(markets)

    if counters is not None:
        # THE ARRIVAL MODE REPORTS ITS OWN COST, and that is the reachability
        # proof rather than a nicety. A counter that only exists on the new path
        # cannot show `off != on`; `learnings.md` calls the alternative
        # instrument blindness. This is what the ~800-in-window-cut-per-tick
        # reading was taken with.
        counters.update(
            _relevance_report(
                per_series_markets,
                kept=all_markets,
                board_dates=board_dates,
                sport_of=sport_of,
                mode="arrival",
            )
        )
    return all_markets, trimmed, kept_by_sport


def _relevance_report(
    per_series_markets: Sequence[tuple[float, str, list[dict[str, Any]]]],
    *,
    kept: Sequence[Mapping[str, Any]],
    board_dates: Sequence[str] | None,
    sport_of: Mapping[str, str],
    mode: str,
) -> dict[str, Any]:
    """kept/cut and how many of each were in the board's window.

    SCORES A SELECTION IT DID NOT MAKE, which is the only way the OLD rule's
    in-window cut can be counted at all -- and that number is what proves the
    new rule is worth having. Matched on object IDENTITY: the arrival path's
    slices hold the same dicts, so this cannot be fooled by a repeated ticker
    the way a name-keyed set would be.
    """
    from syndicate.features.shared.kalshi_catalogue import game_date_from_ticker

    sports = sorted(set(sport_of.values()))
    (start, _anchor), ends = trim_windows(board_dates or [], sports)
    kept_ids = {id(m) for m in kept}

    dates: list[str | None] = []
    in_window: list[bool] = []
    keep_idx: set[int] = set()
    cut_idx: set[int] = set()
    by_sport_cut: dict[str, int] = {}
    for _age, series, markets in per_series_markets:
        sport = sport_of.get(series, "unmapped")
        end = ends.get(sport, start)
        for market in markets:
            i = len(dates)
            day = game_date_from_ticker((market or {}).get("ticker"))
            dates.append(day)
            inside = day is not None and start <= day <= end
            in_window.append(inside)
            if id(market) in kept_ids:
                keep_idx.add(i)
            else:
                cut_idx.add(i)
                if inside:
                    by_sport_cut[sport] = by_sport_cut.get(sport, 0) + 1

    out: dict[str, Any] = {
        "mode": mode,
        "offered": len(dates),
        "window": f"{start}..{max(ends.values()) if ends else start}",
        "board_dates": list(board_dates or []),
    }
    out.update(relevance_counters(keep_idx, cut_idx, in_window, dates))
    out["cut_in_window_by_sport"] = dict(sorted(by_sport_cut.items()))
    return out


def _trim_by_relevance(
    per_series_markets: list[tuple[float, str, list[dict[str, Any]]]],
    demand: Mapping[str, int] | None,
    *,
    board_dates: Sequence[str] | None,
    counters: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], int, dict[str, int]]:
    """The same two passes, the same budget, ordered by BOARD RELEVANCE.

    THE ONLY THING THAT CHANGES IS WHICH MARKETS FILL THE SLOTS. Pass 1 still
    gives each sport `_sport_slot_caps`' allowance and pass 2 still hands the
    leftovers out sport-blind to `MAX_STORED_MARKETS`; what was `markets[:room]`
    in both is now `select_by_relevance`, so the cut falls on markets the join
    could not have priced anyway instead of on whichever rungs Kalshi listed
    last.

    PASS 1 IS PER SPORT, NOT PER SERIES, and that matters: a sport's allowance
    used to be consumed by whichever of its series was freshest, so MLB's
    innings ladder could spend the sport's whole budget while `KXMLBGAME` --
    today's moneyline -- got nothing. Within the sport, series stay in staleness
    order and that order is the selector's tie-break, so freshness still decides
    between two equally relevant markets.

    OUTPUT ORDER IS THE INPUT'S: series in staleness order, markets in the order
    they arrived, minus the cut ones. A selection change that also reorders
    makes an unrelated regression impossible to attribute -- the same rule
    `select_markets_for_cap` states.
    """
    from syndicate.features.shared.kalshi_catalogue import (
        game_date_from_ticker,
        sport_for_series,
    )

    ordered = sorted(per_series_markets, key=lambda item: item[0])
    sport_of = {
        series: (str(sport_for_series(series) or "").strip().lower() or "unmapped")
        for _age, series, _m in ordered
    }
    caps = _sport_slot_caps(sorted(set(sport_of.values())), demand)
    (start, _anchor), ends = trim_windows(board_dates or [], sorted(set(sport_of.values())))

    # One flat index space, built in EMISSION order, so a keep-set can be
    # decided globally and then emitted without reordering anything.
    flat: list[dict[str, Any]] = []
    flat_sport: list[str] = []
    dates: list[str | None] = []
    in_window: list[bool] = []
    window_end: list[str] = []
    spans: list[tuple[str, int, int]] = []
    for _age, series, markets in ordered:
        sport = sport_of[series]
        end = ends.get(sport, start)
        begin = len(flat)
        for market in markets:
            day = game_date_from_ticker((market or {}).get("ticker"))
            flat.append(market)
            flat_sport.append(sport)
            dates.append(day)
            window_end.append(end)
            in_window.append(day is not None and start <= day <= end)
        spans.append((series, begin, len(flat)))

    by_sport_idx: dict[str, list[int]] = {}
    for i, sport in enumerate(flat_sport):
        by_sport_idx.setdefault(sport, []).append(i)

    keep: set[int] = set()
    kept_count = 0
    # PASS 1 -- the floor/allowance pass. Sports are taken in the order their
    # freshest series appears, which is the order the old loop reached them in.
    seen_order: list[str] = []
    for sport in flat_sport:
        if sport not in seen_order:
            seen_order.append(sport)
    for sport in seen_order:
        idxs = by_sport_idx.get(sport) or []
        allowance = caps.get(sport, PER_SPORT_FLOOR_MARKETS) if caps else PER_SPORT_FLOOR_MARKETS
        room = min(max(0, allowance), max(0, MAX_STORED_MARKETS - kept_count))
        chosen = select_by_relevance(
            idxs,
            room,
            dates,
            in_window,
            window_end=window_end,
            undated_reserve=_trim_undated_reserve(room),
        )
        keep |= chosen
        kept_count += len(chosen)

    # PASS 2 -- the leftovers, sport-blind, to the global bound. Sport-blind is
    # deliberate and unchanged; what changes is that a leftover in the board's
    # window now outranks a leftover three weeks out instead of losing to it on
    # arrival order.
    leftovers = [i for i in range(len(flat)) if i not in keep]
    room = max(0, MAX_STORED_MARKETS - kept_count)
    keep |= select_by_relevance(
        leftovers,
        room,
        dates,
        in_window,
        window_end=window_end,
        undated_reserve=_trim_undated_reserve(room),
    )

    all_markets: list[dict[str, Any]] = []
    kept_by_sport: dict[str, int] = {}
    for series, begin, stop in spans:
        sport = sport_of[series]
        for i in range(begin, stop):
            if i in keep:
                all_markets.append(flat[i])
                kept_by_sport[sport] = kept_by_sport.get(sport, 0) + 1
    trimmed = len(flat) - len(all_markets)

    if counters is not None:
        cut_idx = set(range(len(flat))) - keep
        by_sport_cut: dict[str, int] = {}
        for i in cut_idx:
            if in_window[i]:
                by_sport_cut[flat_sport[i]] = by_sport_cut.get(flat_sport[i], 0) + 1
        counters.update(
            {
                "mode": "date_aware",
                "offered": len(flat),
                "window": f"{start}..{max(ends.values()) if ends else start}",
                "board_dates": list(board_dates or []),
                **relevance_counters(keep, cut_idx, in_window, dates),
                "cut_in_window_by_sport": dict(sorted(by_sport_cut.items())),
            }
        )
    return all_markets, trimmed, kept_by_sport


def run_kalshi_odds_refresh(*, force: bool = False) -> dict[str, Any]:
    """Bounded wrapper. The AGGREGATE budget lives here, at the only place that
    knows a whole tick is one unit of work -- `max_pages` bounds one call's
    paging and this loop makes up to `series_per_tick()` (150) of them.

    Applied for EVERY caller (`intelligence_state`'s board build,
    `run_live_odds_refresh_worker`, `venue_odds_loop`) rather than at each call
    site, so a new caller inherits the bound instead of having to remember it.
    """
    from syndicate.features.shared.kalshi_client import request_budget

    budget = refresh_budget_seconds()
    if budget <= 0:
        return _run_kalshi_odds_refresh_unbounded(force=force)
    with request_budget(budget):
        return _run_kalshi_odds_refresh_unbounded(force=force)


def _run_kalshi_odds_refresh_unbounded(*, force: bool = False) -> dict[str, Any]:
    """Refresh whichever series are due, merge, record, write.

    Returns EVERY series' markets, not just the ones fetched this call. With a
    per-series clock the alternative is that three quarters of the board's
    Kalshi prices vanish on every tick -- the merge is not an optimisation, it
    is what makes a staggered fetch usable at all.

    `force=True` bypasses the enable flag, the per-series clock and the
    per-tick cap: that is what a manual probe wants.
    """
    from syndicate.features.shared.kalshi_client import budget_remaining, request_budget
    if not (force or kalshi_odds_enabled()):
        return {"status": "skipped", "reason": "disabled"}

    # BEFORE `sports_series()` is read, because it decides what that returns.
    # DISCOVERY GETS A SHARE, NOT THE WHOLE TICK. It runs before the price
    # loop, so without its own sub-budget one slow catalogue call spends
    # everything and the series fetches -- the actual work -- get nothing.
    # Observed exactly that while testing this wiring: a discovery timeout left
    # `BUDGET_STOP fetched=0 unattempted=25`. `request_budget` nests by keeping
    # the TIGHTER deadline, so this can only ever shrink the outer bound.
    _tick_budget = refresh_budget_seconds()
    if _tick_budget > 0:
        with request_budget(min(DISCOVERY_BUDGET_SECONDS, _tick_budget * 0.2)):
            discovery = ensure_series_discovered()
    else:
        discovery = ensure_series_discovered()
    if discovery.get("status") == "ok":
        print(
            f"[kalshi_odds] SERIES_DISCOVERY catalogue={discovery.get('catalogue')}"
            f" prop_series={discovery.get('prop_series')}"
            f" game_series={discovery.get('game_series')}"
            f" added={discovery.get('added')}",
            flush=True,
        )
    elif discovery.get("status") == "error":
        # Named, and NOT fatal -- the hand-registered series still price.
        print(
            f"[kalshi_odds] SERIES_DISCOVERY_FAILED reason={discovery.get('reason')}",
            flush=True,
        )

    from syndicate.features.shared.kalshi_catalogue import game_date_from_ticker
    from syndicate.features.shared.refresh_state_store import read_json_file, write_json_file

    path = markets_artifact_path()
    try:
        state = read_json_file(path) or {}
    except Exception:
        state = {}
    per_series: dict[str, Any] = dict(state.get("series") or {})
    # Stored rows are compacted (`_compact_market`); everything below reads
    # full rows, including the merge that carries unfetched series forward.
    _expand_stored_series(per_series)

    wanted = sports_series()
    interval = refresh_interval_seconds()

    # HOT FIRST, on their own shorter clock. Without this a series with a
    # resting order waits behind up to 150 nobody is trading, because the queue
    # ordered by age alone and could not tell the two apart.
    hot = hot_series() & set(wanted)
    hot_due = (
        list(hot)
        if force
        else _due_series(state, tuple(sorted(hot)), hot_refresh_interval_seconds())
    )
    due = (
        wanted
        if force
        else _due_series(state, wanted, interval, dormant_interval=dormant_interval_seconds())
    )

    # A failed series backs off on its OWN shorter clock. Without this a venue
    # that is 403ing or rate-limiting us is retried every board build -- every
    # ~2 minutes -- which is how the 2026-08-23 429s happened.
    if not force:
        due = [s for s in due if not _backing_off(per_series.get(s) or {}, interval)]

    cap = series_per_tick()
    if force:
        fetching = due
    else:
        # Hot series are fetched IN ADDITION to the cap, not out of it. They
        # are few -- bounded by the per-day order cap -- and letting them
        # consume the cold budget would starve discovery of exactly the markets
        # we are not yet trading but might.
        cold = [s for s in due if s not in set(hot_due)]
        fetching = hot_due + cold[:cap]
    if hot_due:
        print(
            f"[kalshi_odds] HOT_SERIES n={len(hot_due)} series={sorted(hot_due)[:8]}"
            f" interval_s={hot_refresh_interval_seconds()}",
            flush=True,
        )

    fetched: dict[str, Any] = {}
    spacing = request_spacing_seconds()
    budget_stopped = 0
    for index, series in enumerate(fetching):
        # BEFORE the request, not after. A series we never attempt keeps its old
        # `attempted_at`, so it stays DUE and the next tick picks it up -- the
        # queue drains rather than skipping. Stamping it here, or letting a
        # partial fetch through, would mark it a successful empty read and take
        # it off the board for `dormant_interval_seconds`.
        remaining = budget_remaining()
        if remaining is not None and remaining <= 0.0:
            budget_stopped = len(fetching) - index
            break
        # SPACING, NOT A SMALLER CAP. The cap bounds how many; only this bounds
        # how FAST, and the 2026-08-23 http_429s came from rate, not count.
        # Skipped before the first call so a one-series tick pays nothing.
        if index and spacing:
            time.sleep(spacing)
        result = fetch_series_markets(series)
        if result.get("strategy") == "budget":
            # Belt and braces: the pre-check above should mean we never get
            # here. Write NO state for this series and stop.
            budget_stopped = len(fetching) - index
            break
        markets = result.get("markets") or []
        entry = dict(per_series.get(series) or {})
        entry["attempted_at"] = _now_stamp()
        entry["strategy"] = result.get("strategy")
        entry["reason"] = result.get("reason")
        # AN EMPTY SERIES IS A SUCCESSFUL READ OF AN EMPTY BOOK, and telling
        # that apart from a FAILED read is what keeps this queue moving.
        #
        # `fetched_at` used to move only when markets came back. The intent was
        # right -- a failure that stamped it would blank the series for an
        # interval AND start its clock. But a series that genuinely has no open
        # markets never got stamped either, so `_due_series` saw `age=None`,
        # sorted it at `inf` ahead of everything, and it returned to the front
        # of the queue on EVERY tick, forever. Backoff cannot absorb that: it
        # lasts `min(interval, FAILED_RETRY_SECONDS)` and ticks are ~15 minutes
        # apart, so it has always expired.
        #
        # MEASURED 2026-08-25T16:41:09Z and again at 16:56:45Z, identical:
        #
        #   TICK series_wanted=191 due=191 fetched=12 cap=12 markets=883
        #     this_tick={'KXATTENDMLB': (0,'series_filter'),
        #                'KXMLBASGAME': (0,'series_filter'),
        #                'KXMVENBASINGLEGAME': (0,'series_filter'),
        #                'KXNBA1HSPREAD': (0,'series_filter'), ...}  ALL ZERO
        #     oldest_s=142655
        #
        # Twelve of twelve slots spent on attendance markets, the All-Star
        # game, parlay series and NBA quarter lines in AUGUST -- while the
        # oldest live series sat 39.6 HOURS stale. The whole per-tick budget,
        # every tick, on series that can never return anything this month.
        #
        # It also inverts the economy of auto-discovery: every newly registered
        # out-of-season series joins the permanent front of the queue, so
        # REGISTERING MORE SERIES MAKES COVERAGE WORSE. That is the mechanism
        # behind "whack-a-mole" -- not a missing grammar, a starved queue.
        #
        # So the stamp follows the READ, not the payload: a strategy that ran
        # and returned an empty list is fetched. `filter_ignored` and `failed`
        # still leave the stamps disagreeing, which is what `_backing_off`
        # reads, so a real failure behaves exactly as before.
        read_succeeded = result.get("strategy") == "series_filter"
        if markets:
            entry["markets"] = markets
            entry["count"] = len(markets)
        elif read_succeeded:
            # Keep the last known markets rather than blanking: an empty read
            # is "nothing open right now", not "the previous prices were
            # wrong". `_seconds_since(fetched_at)` still ages them, and the
            # merge reports `oldest_s`, so staleness stays visible.
            entry["count"] = 0
        if markets or read_succeeded:
            entry["fetched_at"] = entry["attempted_at"]
        per_series[series] = entry
        fetched[series] = {"count": len(markets), "strategy": result.get("strategy")}

    if budget_stopped:
        # VISIBLE, or a shrinking tick looks like a shrinking venue. The
        # un-attempted series keep their old stamps and are still due next tick.
        print(
            f"[kalshi_odds] BUDGET_STOP budget_s={refresh_budget_seconds()}"
            f" fetched={len(fetched)} unattempted={budget_stopped}"
            f" of={len(fetching)}",
            flush=True,
        )

    # MERGE. Every series' last good markets, whether or not it was fetched now.
    #
    # PER-SERIES BOUND FIRST, so one ladder cannot crowd out a whole sport.
    staleness: dict[str, int] = {}
    per_series_markets: list[tuple[float, str, list[dict[str, Any]]]] = []
    # EVERY MARKET, BEFORE ANY BOUND. This is what the daily book records, and
    # keeping it separate is the whole justification for bounding the working
    # set at all -- see `_record_daily_book`.
    full_markets: list[dict[str, Any]] = []
    trimmed = 0
    # WHAT THE PER-SERIES CAP COSTS, BY DATE, MEASURED ON THE MARKETS IT CUTS.
    #
    # `BY_GAME_DATE` is built from the WORKING SET, so it can only ever show
    # SURVIVORS. Reading the cut markets' dates off the kept markets' dates is
    # the same inference that produced `#370` and its diagnostic sequel: a
    # number that describes one population being read as if it described
    # another. This counts the cut ones directly, which is the only way the
    # question is answerable.
    #
    # It exists to gate a change rather than to decorate the log. Measured
    # 2026-08-26T01:49:32Z, `trimmed=8744` of 14,744 fetched -- 59% discarded
    # before the join runs -- with `KXMLBHRR` 1147 -> 400, `KXMLBTB` 879 -> 400
    # and `KXMLBHIT` 744 -> 400, all three series dated entirely to the board's
    # own slate. IF those cuts are mostly the board's date, re-prioritising
    # eviction recovers ~1,600 joinable markets; if they are mostly lookahead,
    # it recovers close to nothing. Same code either way, opposite verdicts, and
    # nothing already logged separates them.
    cap_cost: list[tuple[int, str, int, dict[str, int]]] = []
    # WHICH 400 SURVIVE, and what the losers were. `cap_cost` says what date the
    # cut markets carried; this says whether the cut was AVOIDABLE -- a cut
    # market inside the board window is a rung the join could have priced and
    # now cannot, while a cut December future costs nothing. That is the number
    # a future session needs to judge whether 400 is still the right budget, and
    # the old slice could not produce it.
    precap_select: list[tuple[int, str, dict[str, int]]] = []
    precap_window = board_window_dates()
    precap_date_aware = precap_date_aware_enabled()
    # THE BOARD'S LINES, as the previous join recorded them -- see
    # `PRECAP_BOARD_LINE_ADJACENT_POINTS`. `{}` with the flag on is a cold start
    # (nothing joined within the demand window) and selects exactly as the
    # fill rule would; `demand_events=0` on the line says so.
    precap_board_lines = precap_board_lines_enabled()
    line_demand = board_line_demand_from_state(state) if precap_board_lines else {}
    line_code_names: dict[str, dict[str, str]] | None = None
    line_stats: dict[str, int] = {}
    line_seconds = 0.0
    # The kept lists, reused by the persistence shrink below so the ARTIFACT and
    # the working set hold the same 400. Selecting twice by two rules would give
    # the board a different set from the one this tick's join measured.
    kept_by_series: dict[str, list[dict[str, Any]]] = {}
    for series in wanted:
        entry = per_series.get(series) or {}
        markets = list(entry.get("markets") or [])
        full_markets.extend(markets)
        if len(markets) > MAX_MARKETS_PER_SERIES:
            distances: list[float | None] | None = None
            if line_demand:
                line_started = time.monotonic()
                try:
                    if line_code_names is None:
                        # Kalshi's own club code -> name pairing, derived the way
                        # the join derives it: from every series, not this one.
                        from syndicate.features.shared.kalshi_board_join import (
                            build_club_code_names,
                        )

                        line_code_names = build_club_code_names(
                            [
                                market
                                for name in wanted
                                for market in ((per_series.get(name) or {}).get("markets") or [])
                            ]
                        )
                    distances = board_line_distances(
                        markets, line_demand, code_names=line_code_names, stats=line_stats
                    )
                except Exception as exc:  # noqa: BLE001 -- an optimisation must not cost the tick its write
                    distances = None
                    print(
                        f"[kalshi_odds] PRECAP_BOARD_LINES_FAILED series={series}"
                        f" {type(exc).__name__}: {exc}",
                        flush=True,
                    )
                line_seconds += time.monotonic() - line_started
            markets, cut_markets, select_counts = select_markets_for_cap(
                markets,
                MAX_MARKETS_PER_SERIES,
                precap_window,
                date_aware=precap_date_aware,
                line_distance=distances,
            )
            trimmed += select_counts["cut"]
            precap_select.append((select_counts["cut_in_window"], series, select_counts))
            # THE CUT SLICE, before it stops existing. Dated with the SAME
            # function the join uses, so the two numbers are comparable; an
            # undatable ticker is named rather than dropped, for the reason
            # `board_by_game_date` gives at length.
            cut_dates: dict[str, int] = {}
            for cut_market in cut_markets:
                cut_date = game_date_from_ticker(cut_market.get("ticker")) or "<undatable_ticker>"
                cut_dates[cut_date] = cut_dates.get(cut_date, 0) + 1
            cap_cost.append(
                (select_counts["cut"], series, select_counts["fetched"], cut_dates)
            )
            kept_by_series[series] = markets
        age = _seconds_since(entry.get("fetched_at"))
        if age is not None:
            staleness[series] = int(age)
        per_series_markets.append((age if age is not None else float("inf"), series, markets))

    # BIGGEST LOSSES FIRST, and BOUNDED -- a per-tick line naming every capped
    # series would be the `MAX_UNREADABLE_SAMPLES` mistake again, where the
    # noisiest families reached the cap first and the interesting ones were
    # counted but never sampled. The TOTAL is always reported, so a bounded list
    # cannot read as a complete one.
    if cap_cost:
        cap_cost.sort(reverse=True)
        shown = cap_cost[:MAX_CAP_COST_SERIES]
        print(
            f"[kalshi_odds] PRECAP_CUT_BY_DATE capped_series={len(cap_cost)}"
            f" cut_total={sum(item[0] for item in cap_cost)}"
            f" shown={len(shown)}"
            f" detail={ {series: {'fetched': fetched, 'cut': cut_n, 'cut_by_date': dates} for cut_n, series, fetched, dates in shown} }",
            flush=True,
        )

    # OFF AND ON BOTH PRINT THIS, and the numbers differ -- that is the
    # reachability proof. `mode=` names the rule that actually ran, so a flag
    # believed on and inert is readable rather than inferred; `learnings.md`
    # calls the alternative instrument blindness.
    #
    # `cut_in_window` is the whole point of the line. It is the count of rungs
    # the join could have priced and cannot, which under `mode=arrival` is what
    # the old slice was throwing away and under `mode=date_aware` should fall to
    # zero unless a single series' in-window ladder alone exceeds the budget.
    #
    # READ IT BESIDE `PRECAP_CUT_BY_DATE`, NOT ALONE. A WEEKLY sport has nothing
    # inside a today+2 window on a Tuesday, so `cut_in_window=0` there means
    # "the cut was all forward games", not "the cut was free" -- measured
    # 2026-09-08, `KXNCAAFTOTAL` cut 1,044 rungs of the coming Saturday with
    # zero in-window. The date histogram beside it is what carries that.
    if precap_select:
        precap_select.sort(reverse=True)
        shown_sel = precap_select[:MAX_CAP_COST_SERIES]
        # `mode=board_lines` carries its own fields; off prints exactly what it
        # always did. `fill=` is the rule that spends what the board did not
        # ask for, `cut_at_line_total` is the rungs the join could have priced
        # and cannot, and `events_resolved` says whether the demand met Kalshi
        # at all -- a flag that is on and resolving nothing reads as `0/N`.
        line_fields = ""
        if precap_board_lines:
            line_fields = (
                f" fill={'date_aware' if precap_date_aware else 'arrival'}"
                f" demand_events={len(line_demand)}"
                f" events_resolved={line_stats.get('events_resolved', 0)}/{line_stats.get('events', 0)}"
                f" kept_at_line_total={sum(item[2].get('kept_at_line', 0) for item in precap_select)}"
                f" cut_at_line_total={sum(item[2].get('cut_at_line', 0) for item in precap_select)}"
                f" kept_adjacent_total={sum(item[2].get('kept_adjacent', 0) for item in precap_select)}"
                f" line_select_s={line_seconds:.2f}"
            )
        mode = (
            "board_lines"
            if precap_board_lines
            else ("date_aware" if precap_date_aware else "arrival")
        )
        print(
            "[kalshi_odds] PRECAP_SELECT"
            f" mode={mode}"
            f" window={precap_window[0]}..{precap_window[1]}"
            f" cap={MAX_MARKETS_PER_SERIES}"
            f" undated_reserve={PRECAP_UNDATED_RESERVE}"
            f"{line_fields}"
            f" capped_series={len(precap_select)}"
            f" fetched_total={sum(item[2]['fetched'] for item in precap_select)}"
            f" kept_total={sum(item[2]['kept'] for item in precap_select)}"
            f" cut_total={sum(item[2]['cut'] for item in precap_select)}"
            f" kept_in_window_total={sum(item[2]['kept_in_window'] for item in precap_select)}"
            f" cut_in_window_total={sum(item[2]['cut_in_window'] for item in precap_select)}"
            f" shown={len(shown_sel)}"
            f" detail={ {series: counts for _, series, counts in shown_sel} }",
            flush=True,
        )

    # THE TRIM IS BY STALENESS, WHICH IS WHAT THIS ALWAYS CLAIMED TO DO.
    #
    # It said "Trimmed OLDEST-SERIES-FIRST and reported, never silently" and
    # the code was `all_markets[:MAX_STORED_MARKETS]` -- the alphabetically
    # FIRST N, because `sports_series()` returns `sorted(...)`. `KXWNBA*` sorts
    # last, so the first thing a trim deleted was every WNBA market, silently,
    # while the comment said otherwise. Measured 2026-08-25T17:53:47Z:
    # `markets=6000 trimmed=605` with NCAAF alone contributing thousands.
    #
    # Freshest series are kept: a stale series' prices are the least useful
    # thing in the working set, which is the claim the docstring was making.
    # THE BOARD'S OWN WINDOW, PLUMBED DOWN -- never inferred from `today`.
    # `selected_date` can be FORWARD and is counted in Central, so a trim that
    # assumed today would discard tomorrow's slate on a Friday. `join_to_board`
    # records the dates it actually built for; this reads them back, exactly as
    # `board_demand` already does for sports.
    trim_board_dates = board_dates_from_state(state)
    trim_date_aware = trim_date_aware_enabled()
    trim_counters: dict[str, Any] = {}
    all_markets, trimmed_now, kept_by_sport = _trim_to_storage_bounds(
        per_series_markets,
        demand=state.get("board_demand") if isinstance(state.get("board_demand"), Mapping) else None,
        board_dates=trim_board_dates,
        date_aware=trim_date_aware,
        counters=trim_counters,
    )
    trimmed += trimmed_now
    if trimmed_now:
        print(
            f"[kalshi_odds] TRIM_BY_SPORT kept={len(all_markets)} trimmed={trimmed_now}"
            f" floor={PER_SPORT_FLOOR_MARKETS}"
            f" demand={dict(sorted((state.get('board_demand') or {}).items())) or None}"
            f" kept_by_sport={dict(sorted(kept_by_sport.items()))}",
            flush=True,
        )
        # OFF AND ON BOTH PRINT THIS, with `mode=` naming the rule that ran --
        # the same reachability shape `PRECAP_SELECT` uses one level down, so a
        # flag believed on and inert is READABLE rather than inferred.
        #
        # `cut_in_window` IS THE POINT OF THE LINE. It counts rungs the join
        # could have priced and now cannot. Under `mode=arrival` that was ~800
        # per tick and it ROTATED between ticks; under `mode=date_aware` it
        # should fall to whatever the budget genuinely cannot hold, and
        # `cut_in_window_by_sport` says which slate is paying for it.
        #
        # `board_dates=[]` means the fallback window ran -- nothing has joined
        # in six hours -- and every number on the line should be read as being
        # about a GUESSED window rather than the board's own.
        print(
            "[kalshi_odds] TRIM_SELECT"
            f" mode={trim_counters.get('mode')}"
            f" window={trim_counters.get('window')}"
            f" board_dates={trim_counters.get('board_dates')}"
            f" bound={MAX_STORED_MARKETS}"
            f" floor={PER_SPORT_FLOOR_MARKETS}"
            f" offered={trim_counters.get('offered')}"
            f" kept={trim_counters.get('kept')}"
            f" cut={trim_counters.get('cut')}"
            f" kept_in_window={trim_counters.get('kept_in_window')}"
            f" cut_in_window={trim_counters.get('cut_in_window')}"
            f" kept_undated={trim_counters.get('kept_undated')}"
            f" cut_undated={trim_counters.get('cut_undated')}"
            f" cut_in_window_by_sport={trim_counters.get('cut_in_window_by_sport')}",
            flush=True,
        )

    # THE COMPLETE SET, NOT THE WORKING SET.
    #
    # This was called with `all_markets` -- AFTER the per-series cap and the
    # staleness trim -- which quietly voided the argument that justified those
    # bounds. `6145522ee` said the 400-per-series cap "is safe ONLY because
    # capture moved: `venue_daily_odds` records every market the venue lists".
    # It did not: measured 2026-08-25T18:33:55Z, `trimmed=2121` markets never
    # reached the record, and `KXNCAAFSPREAD`'s ladder was truncated 1994 -> 400
    # in the one place that is supposed to keep whole ladders.
    #
    # A record that inherits the working set's bounds is not a record, and the
    # bound it was used to justify becomes real data loss. The two read from
    # different lists, and this call is placed BEFORE the persistence bound
    # below so that ordering is a fact rather than a comment.
    _record_daily_book(full_markets)

    # NOW SHRINK WHAT IS PERSISTED, having already recorded the whole book.
    #
    # The 400-per-series cap was applied only when BUILDING the working set;
    # `per_series[<ticker>]["markets"]` still held every market with every
    # field, and that dict is what gets written. MEASURED 2026-08-25T18:53:11Z:
    #
    #   KEYVALUE_WRITE_REJECTED size_bytes=8701075 max_bytes=8388608
    #   COMPOSITION series=9196911
    #     KXNCAAFSPREAD=2306201 KXNFLSPREAD=903759 KXNCAAFWINS=645977 ...
    #
    # So the artifact could not be written, `fetched_at` never persisted, and
    # the queue re-fetched the SAME 60 series every tick -- 18:42:40 and
    # 18:53:10 fetched byte-identical lists while `oldest_s` merely aged
    # (146660 -> 147291). A rotation that cannot record its own progress does
    # not rotate.
    #
    # A LEAN ROW, WHICH IS WHAT THE REFUSAL ITSELF PRESCRIBES: "Shrink the
    # payload rather than raising the ceiling". `normalize_market` keeps ~29
    # fields for diagnosis -- bids, volumes, open interest, liquidity, strike
    # type, `missing_fields` -- and the join reads `yes_american`/`no_american`,
    # the classifier reads ticker/series/title, the price lookup reads the ask
    # dollars, and the snapshot reads `close_time`. Nothing downstream of here
    # reads the rest.
    #
    # WHAT SURVIVES WHERE, CORRECTED 2026-09-09. This comment used to end "and
    # the full row survives in the daily book". It did not, and had not since
    # the daily book was written: `venue_daily_odds.kalshi_daily_rows` built a
    # row out of the ASKS ALONE, so the diagnostic fields were dropped at that
    # seam too and this sentence read as a guarantee that nothing was lost. It
    # was the second of two drops, not the safety net for the first.
    #
    # The accurate statement now:
    #
    #   yes_bid / no_bid / bid_size / ask_size / volume / volume_24h /
    #   open_interest / liquidity
    #       SURVIVE, in the daily book -- `DEPTH_FIELDS` on each appended
    #       point, keyed to the tick that observed them. `bid_size`/`ask_size`
    #       are `yes_bid_size_fp`/`yes_ask_size_fp`, added 2026-09-09: SIZE AT
    #       TOUCH, and the only stored numbers that bear on whether a quoted
    #       ask was reachable. `liquidity` is a venue-side placeholder reading
    #       "0.0000" on every open market and is not a substitute for them.
    #   strike_type, custom_strike, rules_primary, result, open_time,
    #   expiration_time, last_price / previous_price, exchange_index,
    #   missing_fields, market_type
    #       DO NOT survive anywhere. They exist for DIAGNOSIS at fetch time,
    #       are printed or asserted on in-process, and end with this tick.
    #       Wanting one of them later means adding it to the daily row, not
    #       here.
    #
    # NOT FILTERED BY GAME DATE, and that was tried and reverted. Dropping
    # undated markets looked attractive -- futures can never match a board row
    # -- but PLAYER PROPS SKIP THE JOIN'S DATE CHECK ENTIRELY (it lives inside
    # the `needs_event_identity` branch), so a prop whose ticker shape does not
    # parse would have been silently dropped from the venue we actually trade.
    # Six tests caught it. Size is a size problem; solve it by size.
    #
    # Safe only because `_record_daily_book(full_markets)` runs ABOVE, on the
    # unbounded, unshrunk set.
    for series in list(per_series):
        entry = per_series.get(series) or {}
        markets = entry.get("markets") or []
        if not markets:
            continue
        if len(markets) > MAX_MARKETS_PER_SERIES:
            # THE SAME 400 THE WORKING SET KEPT, not a second date-blind slice.
            # This is the copy the BOARD reads back (`markets_from_state`), so
            # leaving it on the old rule would have made the selection change
            # invisible to the only consumer that matters -- the fix would have
            # measured itself and shipped nothing.
            markets = kept_by_series.get(series) or select_markets_for_cap(
                markets,
                MAX_MARKETS_PER_SERIES,
                precap_window,
                date_aware=precap_date_aware,
            )[0]
        entry["markets"] = [_compact_market(_lean_market(m)) for m in markets]

    print(
        "[kalshi_odds] TICK"
        f" series_wanted={len(wanted)}"
        f" due={len(due)}"
        f" fetched={len(fetching)}"
        f" cap={cap}"
        f" interval_s={interval}"
        f" markets={len(all_markets)}"
        # Per series, with the STRATEGY beside each count -- a zero from a
        # working filter and a zero from an ignored one are different facts.
        f" this_tick={ {k: (v['count'], v['strategy']) for k, v in fetched.items()} }"
        # How old the OLDEST price in the merged set is. A merged artifact hides
        # staleness by construction unless it is stated.
        f" oldest_s={max(staleness.values()) if staleness else None}"
        f" trimmed={trimmed}",
        flush=True,
    )

    if not all_markets:
        print("[kalshi_odds] EMPTY no series has any markets yet", flush=True)
        state["series"] = per_series
        try:
            write_json_file(path, state)
        except Exception as exc:
            print(f"[kalshi_odds] WRITE_FAILED error={exc}", flush=True)
        return {"status": "empty", "markets": [], "per_series": fetched}

    if fetching:
        # SAMPLE TITLES from what was just fetched, one per series. The title
        # grammar is the last unverified assumption in the chain: `parse_prop_title`
        # reads "Player: N+ stat?" and REFUSES anything else rather than
        # guessing, so a series whose titles are worded differently prices
        # nothing and says so only as a refusal count. One printed title turns
        # that into a one-line fix.
        _seen: set[str] = set()
        for _market in all_markets:
            _series = str(_market.get("series") or "")
            if _series in _seen:
                continue
            _seen.add(_series)
            print(
                f"[kalshi_odds] TITLE {_series} :: {str(_market.get('title'))[:80]!r}"
                f" ticker={_market.get('ticker')}",
                flush=True,
            )

        # Only record history when something was actually re-fetched. Recording
        # on every tick would append the same merged snapshot ~30 times an hour
        # and the "price moved" test would still be doing the real work -- but
        # the `unchanged` counter would stop meaning anything.
        record_and_report(all_markets)
        report_catalogue_gaps(all_markets)

    state["series"] = per_series
    # THE MERGED LIST IS NOT PERSISTED. It is `per_series`' markets
    # concatenated, so storing both wrote the same payload twice -- measured
    # `series=7399941` plus `markets=6682458`, which is how a 13.3MB document
    # exceeded an 8MB ceiling and stopped being written at all. Readers get it
    # from `markets_from_state`.
    state.pop("markets", None)
    state["count"] = len(all_markets)
    state["fetched_at"] = _now_stamp()
    state["staleness_seconds"] = staleness
    try:
        write_json_file(path, state)
    except Exception as exc:
        print(f"[kalshi_odds] WRITE_FAILED error={exc}", flush=True)

    return {
        "status": "ok" if fetching else "cached",
        "markets": all_markets,
        "per_series": fetched,
        "staleness_seconds": staleness,
    }


def report_catalogue_gaps(markets: list[dict[str, Any]]) -> dict[str, Any]:
    """What Kalshi lists that we cannot price yet, by series, with an example.

    THE WORK QUEUE for covering more sports, and the reason this runs at all: a
    count of unmapped markets says nothing actionable, while a series name
    beside a sample title says exactly which registry line to add.
    """
    from syndicate.features.shared.kalshi_catalogue import classify_market, unmapped_series

    priced = sum(1 for m in markets if classify_market(m).get("status") == "ok")
    gaps = unmapped_series(markets)
    print(
        f"[kalshi_odds] CATALOGUE priced={priced} of {len(markets)} gaps={len(gaps)}",
        flush=True,
    )
    for series, info in list(gaps.items())[:5]:
        print(
            "[kalshi_odds] GAP"
            f" series={series}"
            f" count={info.get('count')}"
            f" reason={info.get('reason')}"
            f" detail={info.get('detail')}"
            f" sample={info.get('sample_title')!r}",
            flush=True,
        )
    return gaps


# The fields anything downstream of the artifact actually reads.
#
# SIZE-CONSTRAINED ON PURPOSE, and this tuple is the constraint. Production
# logged `KEYVALUE_WRITE_LARGE ... size_bytes=5314201 warn_bytes=1048576` for
# `kalshi_markets.json`, and the refusal that created the lean row prescribed
# its own fix: "Shrink the payload rather than raising the ceiling". Six more
# fields across ~11,000 markets is exactly the growth that forbids. DEPTH DOES
# NOT BELONG HERE -- it went into the daily book (`venue_daily_odds`), which
# runs on the full unshrunk set and is the capture-first record. Nothing on the
# request path reads a bid or an open interest; if something ever does, that is
# a size decision to argue with a number, not a field to slip in.
#
# What `normalize_market` carries and this drops is now genuinely fetch-time
# diagnosis only -- see the corrected note at the persistence bound above for
# which of those survive in the daily book and which end with the tick.
_LEAN_MARKET_FIELDS = (
    "ticker",
    "event_ticker",
    "series",
    "title",
    "yes_sub_title",
    "no_sub_title",
    "status",
    "yes_ask_dollars",
    "no_ask_dollars",
    "yes_american",
    "no_american",
    "yes_probability",
    "no_probability",
    "close_time",
)


def _lean_market(market: Mapping[str, Any]) -> dict[str, Any]:
    """One market, reduced to what the join, the price lookup and the snapshot
    read. See the size note at the persistence bound."""
    return {field: market.get(field) for field in _LEAN_MARKET_FIELDS}


# STORED ONCE, DERIVED ON READ. Six of the fourteen lean fields are a pure
# function of two others -- `normalize_market` computes `series` and the four
# price fields from the ticker and the asks, and `event_ticker` is the ticker
# less its last segment -- yet they were 2.93 MB of an 8.39 MB payload.
#
# MEASURED 2026-11-04 (lane `kalshi-state-cap`): the stored state reached
# 8,386,958 bytes against the 8,388,608 cap. live-odds-worker's writes were
# REJECTED from 20:40:56Z (8.41 -> 8.56 MB, 40 rejections by 22:33Z) and
# refresh-worker's landed only when they fell just under. This week's college
# pairings (KXNCAAMB* / KXNCAAWB*, 636 KB) were the last increment; the rows
# were already lean, so the shrink the refusal prescribes is in the encoding.
#
# A stored row drops a derivable field only when deriving it gives the value it
# holds, so `_expand_market(_compact_market(row)) == row` for every row
# `normalize_market` produces. Expansion also fills a derivable field stored as
# None: a writer still on the full-row code re-leans a compacted row into
# Nones, and this heals that on the next read instead of persisting it.
_DERIVED_LEAN_FIELDS = (
    "event_ticker",
    "series",
    "yes_probability",
    "yes_american",
    "no_probability",
    "no_american",
)


def _derived_lean_fields(market: Mapping[str, Any]) -> dict[str, Any]:
    from syndicate.features.shared.kalshi_client import (
        dollars_to_american,
        dollars_to_probability,
        series_from_ticker,
    )

    ticker = str(market.get("ticker") or "").strip()
    yes_ask = market.get("yes_ask_dollars")
    no_ask = market.get("no_ask_dollars")
    return {
        "event_ticker": ticker.rsplit("-", 1)[0] if "-" in ticker else None,
        "series": series_from_ticker(ticker),
        "yes_probability": dollars_to_probability(yes_ask),
        "yes_american": dollars_to_american(yes_ask),
        "no_probability": dollars_to_probability(no_ask),
        "no_american": dollars_to_american(no_ask),
    }


def _compact_market(market: Mapping[str, Any]) -> dict[str, Any]:
    """A lean row without the fields `_expand_market` re-derives exactly."""
    derived = _derived_lean_fields(market)
    return {
        field: value
        for field, value in market.items()
        if not (field in derived and value == derived[field])
    }


def _expand_market(market: Mapping[str, Any]) -> Mapping[str, Any]:
    """A stored row with its derivable fields restored. Full rows pass through."""
    if all(market.get(field) is not None for field in _DERIVED_LEAN_FIELDS):
        return market
    derived = _derived_lean_fields(market)
    out = dict(market)
    for field, value in derived.items():
        if out.get(field) is None:
            out[field] = value
    return out


def _expand_stored_series(per_series: Mapping[str, Any]) -> None:
    """Expand every stored entry's markets IN PLACE, keeping the entries the
    same objects the state holds, as the plain read always did."""
    for entry in per_series.values():
        if isinstance(entry, dict) and entry.get("markets"):
            entry["markets"] = [_expand_market(m) for m in entry["markets"]]


def _record_daily_book(markets: list[dict[str, Any]]) -> None:
    """Write the venue-native daily odds files. Never fatal.

    CAPTURE-FIRST, and that is the whole point: this records EVERY market the
    fetch returned, including the ones the board join refuses. Today an
    unparsed family is invisible -- not refused, not counted, not stored -- so
    the only way to find it is for a human to notice it on the venue's site.
    Here it becomes a counted row carrying its raw title.

    Non-fatal by construction. A history write failing must not cost the board
    the prices it just fetched, and it is REPORTED rather than swallowed: a
    silent failure here looks exactly like a venue that lists nothing.
    """
    try:
        from syndicate.features.shared.venue_daily_odds import (
            format_depth_coverage,
            kalshi_daily_rows,
            record_venue_book,
        )

        # Kalshi's markets come straight from the tick that just fetched them,
        # so the source stamp is now. Passed anyway rather than omitted: the
        # field exists to say whether the feed advanced, and a recorder that
        # only sometimes receives it cannot answer that for every venue.
        from syndicate.features.shared.venue_daily_odds import _utc_now

        report = record_venue_book(
            "kalshi", kalshi_daily_rows(markets), source_fetched_at=_utc_now()
        )
    except Exception as exc:
        print(f"[kalshi_odds] DAILY_BOOK_FAILED {type(exc).__name__}: {exc}", flush=True)
        return
    print(
        "[kalshi_odds] DAILY_BOOK"
        f" status={report.get('status')}"
        f" files={report.get('files')}"
        f" errors={report.get('file_errors')}"
        f" listed={report.get('listed')}"
        f" parsed={report.get('parsed')}"
        f" opened={report.get('opened')}"
        f" appended={report.get('appended')}"
        # The counters that make `appended=0` readable -- no id, no price, and
        # nothing moved are three different problems with three different
        # fixes. Polymarket's book read `appended=0` for a whole day and this
        # line could not have said which.
        f" unchanged={report.get('unchanged')}"
        f" unpriced={report.get('unpriced')}"
        f" no_id={report.get('skipped_no_id')}"
        # Rows with no readable sport or game date -- futures land here, which
        # is correct: a season-long market has no game day to be filed under.
        f" undated={report.get('undated')}"
        # Sports we do not model, counted by name. Polymarket's soccer league
        # codes surface here -- real markets in a sport we DO model, under
        # names we have not yet read.
        f" skipped={report.get('skipped_total')}"
        f" skipped_by_sport={report.get('skipped_by_sport')}"
        # THE COVERAGE GAP, BY FAMILY. Empty means every market Kalshi listed
        # for these sports was named, which has never yet been true.
        f" unparsed={report.get('unparsed_by_family')}"
        # DEPTH CAPTURE, AND THIS IS THE ONLY INSTRUMENT THAT REPORTS IT.
        # `52a995f2` began storing six Kalshi liquidity fields on every point
        # and shipped no way to tell whether any of them landed:
        # `reports/intelligence/venue_odds/` sits on the worker's mounted disk
        # (`#637`) and is deliberately NOT in `HOT_ARTIFACT_PATTERNS`, so
        # `/api/ops/artifacts/export` returns nothing for it and the files are
        # too large and too fast-growing to publish -- the module's own note
        # says "shrink the payload rather than raising the ceiling". A counter
        # makes the state readable at a fixed, tiny cost instead.
        #
        # WHAT IT DOES NOT SAY: nothing here is evidence that the depth is
        # CONSUMED. It is written and unread. The fill measurement it exists to
        # enable is still owed, and this line must not be quoted as proof that
        # one exists.
        f" {format_depth_coverage(report)}"
        f" detail={report.get('detail')}",
        flush=True,
    )


def _now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_and_report(markets: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep the price point, then say what has moved and what closes when.

    Wrapped and non-fatal: a history write failing must not cost the board the
    prices it just fetched. It is reported rather than swallowed -- a silent
    history failure looks identical to "nothing has moved yet" forever.
    """
    from syndicate.features.shared.kalshi_board import (
        board_by_game_date,
        movement_report,
        record_snapshot,
    )

    try:
        recorded = record_snapshot(markets)
    except Exception as exc:
        print(f"[kalshi_odds] HISTORY_FAILED error={exc}", flush=True)
        return {"status": "error"}

    print(
        "[kalshi_odds] HISTORY"
        f" status={recorded.get('status')}"
        f" opened={recorded.get('opened')}"
        f" appended={recorded.get('appended')}"
        f" unchanged={recorded.get('unchanged')}"
        f" tickers={recorded.get('tickers')}"
        f" trimmed_points={recorded.get('trimmed_points')}"
        f" trimmed_tickers={recorded.get('trimmed_tickers')}",
        flush=True,
    )

    dates = board_by_game_date(markets)
    # BOTH GROUPINGS, side by side, because the GAP between them is the finding.
    # `BY_GAME_DATE` used to be grouped on `close_time` -- a settlement deadline
    # up to four days after first pitch (`#370`). On 2026-08-25 a reader took
    # three of these readings whose earliest key was `2026-08-27`, concluded the
    # working set held nothing for the board's date, and started designing a
    # bound on that; two of that date's markets were in the very same set. A
    # name and a field disagreed and one printed number could not show it.
    print(f"[kalshi_odds] BY_GAME_DATE {dates.get('by_date_series')}", flush=True)
    print(f"[kalshi_odds] BY_CLOSE_DATE {dates.get('by_close_date')}", flush=True)

    # WHICH FIELD IS THE GAME DATE? ANSWERED: the TICKER's event segment does,
    # and no time field does. This probe asked the question -- measured
    # 2026-08-23, all 154 markets across two series reported the same
    # `close_time` date and 137 different pitchers do not all pitch on one day
    # -- and `game_date_from_ticker` is the answer it produced.
    #
    # It stays because the answer needs to keep being visible. One line per
    # series carries the ticker and all three time fields together, so the
    # four-day gap is READABLE per market rather than inferable from the two
    # histograms above. The cost of it not being readable is recorded there.
    seen_series: set[str] = set()
    for market in markets:
        series = str(market.get("series") or "")
        if series in seen_series:
            continue
        seen_series.add(series)
        print(
            "[kalshi_odds] DATE_FIELDS"
            f" series={series}"
            f" ticker={market.get('ticker')}"
            f" event_ticker={market.get('event_ticker')}"
            f" open={market.get('open_time')}"
            f" close={market.get('close_time')}"
            f" expiration={market.get('expiration_time')}"
            f" title={str(market.get('title'))[:70]!r}",
            flush=True,
        )
        if len(seen_series) >= 3:
            break

    try:
        moves = movement_report(top=8)
    except Exception as exc:
        print(f"[kalshi_odds] MOVES_FAILED error={exc}", flush=True)
        return recorded

    print(
        "[kalshi_odds] MOVES"
        f" tracked={moves.get('tickers')}"
        f" moved={moves.get('moved')}"
        f" unmoved={moves.get('unmoved')}"
        # `too_new` is NOT folded into `unmoved`: one observation means we have
        # not watched long enough, which licenses waiting, while unmoved licenses
        # concluding. Same number, opposite decision.
        f" too_new={moves.get('too_new')}",
        flush=True,
    )
    for mover in (moves.get("movers") or [])[:5]:
        print(
            "[kalshi_odds] MOVER"
            f" {mover.get('ticker')}"
            f" open={mover.get('opening_yes')}"
            f" now={mover.get('current_yes')}"
            f" move_pts={mover.get('move_points')}"
            f" n={mover.get('observations')}"
            f" since={mover.get('opened_at')}",
            flush=True,
        )
    return recorded


def _ladder_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    """The ladder gate's headline counters, in one dict repr fit for a log line.

    The full `ladder_monotonic` block carries per-market breakdowns and sampled
    ladders; those are for a diagnostic, not for the line other tools grep. What
    survives here is the minimum that makes the gate readable: the mode it ran
    in, the DENOMINATOR (`ladders_checked`), what it found, what it did, and how
    big the worst violation was in probability points.
    """
    block = report.get("ladder_monotonic")
    if not isinstance(block, Mapping):
        # An older join, or one that did not run the block. Says so rather than
        # printing zeros -- a zero and an absent instrument read identically,
        # and that confusion is what `learnings.md` calls instrument blindness.
        return {"mode": "absent"}
    return {
        k: block.get(k)
        for k in (
            "mode",
            "rungs_seen",
            "ladders_checked",
            "ladders_monotonic",
            "ladders_violating",
            "ladders_refused",
            "worst_violation_points",
        )
    }


def join_to_board(
    markets: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    *,
    selected_date: str | None = None,
) -> dict[str, Any]:
    """Pair Kalshi's real prices with the board, and report the coverage.

    THE NUMBER THIS WHOLE THREAD HAS BEEN CHASING. Every Kalshi coverage figure
    reported before this one was OddsAPI's view of Kalshi -- game lines only,
    1.2-3.8% of the board. This is the first that is about Kalshi.
    """
    from syndicate.features.shared.kalshi_board_join import _row_key, join_kalshi_to_board

    report = join_kalshi_to_board(markets, rows, selected_date=selected_date)
    # THE DENOMINATOR FOR `alt_main_collisions`, AND IT IS NOT `board_rows`.
    #
    # The collision counter says how many rows described a bet another row had
    # already described. Its rate is per COLLAPSED KEY, not per row -- and the
    # first production reading (`bd658209`, 2026-09-06) had to be recorded with
    # the caveat that `2 / 1100 board_rows` is NOT comparable to the replay's
    # `~1 per 78 keys`, because the two denominators count different things.
    # This closes that gap: `collisions / collapsed_bet_keys` is now one ratio.
    #
    # Computed HERE rather than returned by the join because
    # `kalshi_board_join.py` is claimed by another lane, and a third concurrent
    # edit to that file is exactly what produced a log line printing
    # `alt_main_collisions` twice. `_row_key` IS the bet identity the collapse
    # keys on, so this recomputes the same number rather than approximating it --
    # pinned by `test_collapsed_bet_keys_is_the_collapse_denominator`, which
    # asserts the identity `len(collapsed) == keys + rows _row_key cannot key`.
    collapsed_bet_keys = len({k for k in (_row_key(r) for r in rows) if k is not None})
    print(
        "[kalshi_odds] BOARD_JOIN"
        f" kalshi_markets={report.get('kalshi_markets')}"
        # `len(rows)`, NOT `report['board_rows']`, AND THE DIFFERENCE IS A FIELD
        # I BROKE. `join_kalshi_to_board` reassigns its `board_rows` name to the
        # output of `_collapse_duplicate_bets` before reporting `len(...)` of
        # it, so the moment the collapse shipped this field silently stopped
        # meaning "rows handed to the join" and started meaning "rows left after
        # deduplication" -- a changed meaning under an unchanged name, on a
        # field other tools already read.
        #
        # It showed up as a discrepancy I then MIS-EXPLAINED in `deploys.md`:
        # the 2026-09-06 20:10 tick logged `board_rows=1100` here and `1102` on
        # the `portfolio_commit` emitter (which takes its own `len`), and I
        # recorded that as the board moving between the two prints. It was not.
        # `1102 - alt_main_collisions(2) = 1100` exactly. Restoring the input
        # count makes the two emitters mean the same thing again, and the
        # post-collapse population is `collapsed_bet_keys` below.
        f" board_rows={len(rows)}"
        f" matched={report.get('matched')}"
        # WHICH SERIES A SEGMENT ROW ACTUALLY MET, both directions. Kalshi lists
        # `KXMLBF5TOTAL-...-5` ("First 5 innings: Over 4.5") and
        # `KXMLBTOTAL-...-5` ("Over 4.5 runs scored") for the SAME game at the
        # SAME strike, and `_row_market()` strips the segment on purpose so both
        # key as (event,'totals',4.5). `_segments_agree` separates them -- but
        # until these were printed, "which contract priced this row" was an
        # inference. Refusals are printed BESIDE matches because
        # `segment_has_no_matching_series: 0` was read three different ways in
        # one day for want of a denominator.
        #
        # NAMED FOR THE REPORT KEY, not shortened: the same token greps the code
        # and the logs. Two sessions added these to this one statement within
        # minutes of each other and the merge emitted BOTH spellings plus
        # `alt_main_collisions` TWICE -- see
        # `test_no_field_is_emitted_twice`, which exists because of that.
        f" segment_matched_series={report.get('segment_matched_series')}"
        f" segment_refused_series={report.get('segment_refused_series')}"
        # ALT/MAIN COLLAPSE RATE. `_row_market()` also strips the `_alt` suffix,
        # so a main-line row and an alternate row for one bet now key
        # identically and `_collapse_duplicate_bets` picks one. This is the rate
        # that tie-break decides; it was returned in the report and printed
        # NOWHERE, so the guard's frequency was unmeasurable in production.
        # Replay measured ~1 per 78 collapsed keys -- a ZERO here is worth a
        # second look, not a celebration.
        f" alt_main_collisions={report.get('alt_main_collisions')}"
        # ...and the denominator BESIDE it, so the rate is legible without a
        # second lookup. `collisions / collapsed_bet_keys` is the ratio the
        # replay put at ~1/78; `collisions / board_rows` is a different and
        # smaller number, and quoting one against the other is the mistake this
        # field exists to stop.
        f" collapsed_bet_keys={collapsed_bet_keys}"
        # THE LADDER GATE, SO IT IS MEASURABLE BEFORE IT IS TRUSTED. It ships
        # in report-only (`SYNDICATE_KALSHI_LADDER_MONOTONIC` absent), which
        # means the ONLY evidence it works is this line: `mode`,
        # `ladders_checked` as the denominator, `ladders_violating` as the
        # finding, `ladders_refused` as what it actually did, and
        # `worst_violation_points` so a violation has a size and not just a
        # count. A gate whose findings cannot be read from production is a
        # gate nobody can decide to turn on.
        #
        # TRIMMED, NOT WHOLE. The report also carries `samples` and the
        # per-market breakdowns; those are dict-of-dict and belong beside
        # `reasons` in a diagnostic, not in the line other tools parse.
        f" ladder_monotonic={_ladder_summary(report)}"
        # Named refusals: "Kalshi has nothing we bet" and "our join is broken"
        # must never share a number. That confusion is #505.
        #
        # LAST ON THE LINE, because it is a dict repr and everything after it is
        # harder to read and to parse.
        f" reasons={report.get('reasons')}",
        flush=True,
    )
    # On a zero-match join, print BOTH SIDES' keys. A count of failures with no
    # way to see the mismatch is the `#505` report, and it took weeks to resolve
    # precisely because nobody could see which field disagreed.
    if not report.get("matched"):
        print(
            "[kalshi_odds] JOIN_KEYS"
            f" kalshi={report.get('kalshi_key_sample')}"
            f" board={report.get('board_key_sample')}"
            f" board_markets={report.get('board_market_vocabulary')}",
            flush=True,
        )
    # THE CLUB CODES, WHENEVER THERE ARE ANY -- NOT ONLY ON A ZERO-MATCH JOIN.
    #
    # This sat inside the `if not matched` block above, and that is precisely
    # why the Kalshi game-line gap stayed invisible. MEASURED 2026-08-25
    # 15:56:35Z:
    #
    #   BOARD_JOIN kalshi_markets=883 board_rows=1290 matched=5
    #     reasons={'event_not_on_our_board': 20, ...}
    #
    # Five player props matched, so `matched` was truthy and the samples never
    # printed -- while all 20 GAME LINES failed event resolution and nothing
    # said which club codes they were. A partial match is the normal state and
    # it was the one state that suppressed the diagnostic.
    #
    # `game_lines_disabled` is ABSENT from those reasons, which is the reading
    # that matters: that counter fires only for a game line whose event
    # RESOLVED, so its absence means zero resolved. Turning
    # `SYNDICATE_KALSHI_GAME_LINES` on would price nothing.
    #
    # WHAT THIS LINE THEN MEASURED, 2026-08-25T16:14:40Z -- and it was NOT the
    # club-code alias gap predicted here:
    #
    #   JOIN_EVENTS unmatched=[{'kalshi': 'ATLMIL',
    #       'ticker': 'KXMLBSPREAD-26AUG231910ATLMIL-MIL4', 'sport': 'mlb'}, ...]
    #
    # Every sample was `ATLMIL` on `26AUG23` -- Atlanta at Milwaukee, two days
    # stale, and a blob the resolver reads correctly. The refusals were dated,
    # not misspelled. Two separate defects made that look like an alias gap,
    # both since fixed in `kalshi_board_join.py`: the date check sat BELOW the
    # resolver, so a stale game could only fail as `event_not_on_our_board`;
    # and the sample was bounded on markets rather than on distinct blobs, so
    # one game consumed all eight slots.
    #
    # The prediction may still be right for the remaining refusals -- it is
    # simply not yet evidence. With the date checked first, whatever
    # `event_not_on_our_board` still counts is an alias gap, and THAT is when
    # this line becomes the work list it was built to be.
    # THE GRAMMAR WORK LIST. `unreadable_title` is the single largest refusal
    # on an MLB slate (216 of 883, 2026-08-25T16:14:40Z) and the one that hides
    # the h2h path: `KXMLBGAME` -- the moneyline series, and the market the
    # rejected live Kalshi order wanted -- has no title grammar at all, so
    # every one of its markets refuses here and no game line ever reaches the
    # resolver. One title per series, so a new market family is visible rather
    # than buried under whichever series is largest.
    if report.get("unreadable_titles"):
        print(
            "[kalshi_odds] JOIN_TITLES"
            f" unreadable={report.get('unreadable_titles')}"
            # The COMPLETE per-series count, which the bounded sample cannot
            # give: it answers "is this market family refusing here at all",
            # where the sample can only answer "what does one of them say".
            f" by_series={report.get('unreadable_by_series')}",
            flush=True,
        )
    if report.get("unmatched_events"):
        print(
            "[kalshi_odds] JOIN_EVENTS"
            f" unmatched={report.get('unmatched_events')}"
            f" board={report.get('board_event_sample')}",
            flush=True,
        )
    _record_board_demand(rows, selected_date=selected_date)
    _capture_kalshi_quotes(report, rows, selected_date=selected_date)
    return report


def _capture_kalshi_quotes(
    report: Mapping[str, Any],
    board_rows: Sequence[Mapping[str, Any]],
    *,
    selected_date: str | None,
) -> None:
    """Write Kalshi's matched prices into `book_quotes`. `#617`.

    WHY HERE. This is the one place that holds Kalshi's own prices already
    paired to board rows. `book_quotes` is otherwise fed from OddsAPI, which
    carries GAME LINES ONLY for exchanges -- measured on MLB 2026-08-31,
    26,710 exchange quotes on game markets and **ZERO on prop markets**, while
    Kalshi filled 23 real MLB prop orders the same day. Anything that reads
    `book_quotes` has been blind to exchange prop prices.

    THIS CHANGES NOTHING THE BOARD RANKS. It only makes the prices visible to
    whatever reads the quote log, which is what turns the prop-side value of
    price-shopping from unmeasurable into measurable. The board change, if the
    measurement justifies one, is a separate decision.

    PER SPORT, because `book_quotes` is sharded per sport. **A match does NOT
    carry a sport** -- verified, neither `matches.append` block writes one -- so
    it is looked up from the BOARD ROW the match paired with, by
    `board_event_id`. That is the same row the join keyed on, so the sport is
    the board's own and not a second derivation. A match whose event is not in
    the board index is dropped rather than filed under a guess: a quote in the
    wrong shard is worse than a missing one, because it would later be read as
    another sport's price.

    NEVER RAISES. The quote log is instrumentation; the join is the product.
    Same contract `append_book_quotes` itself keeps, and the same reason.
    """
    try:
        matches = report.get("matches") if isinstance(report, Mapping) else None
        if not matches:
            return
        from syndicate.features.shared.book_shortlist import (
            QUOTE_SOURCE_FIELD,
            QUOTE_SOURCE_VENUE_DIRECT,
        )
        from syndicate.features.shared.odds_book_quotes import (
            FOOTBALL_PROP_QUOTE_SPORTS,
            append_book_quotes,
            book_quote_prop_market,
            bucket_quote_rows_by_kickoff_date,
            quote_rows_from_kalshi_matches,
        )

        # THE GAME'S IDENTITY, looked up the same way and from the same rows as
        # the sport. A match names its event and nothing else about it, so the
        # quote rows built from matches carried no `home_team`, `away_team` or
        # `commence_time` -- and `book_grid` builds a grid row's identity from
        # the rows it pivots. MEASURED on production 2026-09-10: 261 of 261
        # Kalshi prop rows in web's NFL 09-10 shard had no `commence_time`, so
        # every board row they built fell back to the board date for
        # `game_date` with an empty `matchup`, and the page's game rail folded
        # those label-less groups into ONE card titled "Matchup" holding
        # players from eight different games. First non-empty value per field
        # wins, from ANY row of the event: the index also holds Kalshi-derived
        # rows, whose teams are blank.
        sport_by_event: dict[str, str] = {}
        identity_by_event: dict[str, dict[str, str]] = {}
        for row in board_rows or ():
            if not isinstance(row, Mapping):
                continue
            event_id = str(row.get("event_id") or "").strip()
            sport = str(row.get("sport") or "").strip().lower()
            if event_id and sport:
                sport_by_event.setdefault(event_id, sport)
            if event_id:
                identity = identity_by_event.setdefault(event_id, {})
                for field in ("home_team", "away_team", "commence_time"):
                    value = str(row.get(field) or "").strip()
                    if value and field not in identity:
                        identity[field] = value

        from syndicate.features.shared.kalshi_catalogue import segment_for_series

        by_sport: dict[str, list[dict[str, Any]]] = {}
        no_sport = 0
        segment_skipped = 0
        identity_stamped = 0
        relabelled = 0
        for match in matches:
            if not isinstance(match, Mapping):
                continue
            event_id = str(match.get("board_event_id") or "").strip()
            sport = sport_by_event.get(event_id)
            if not sport:
                no_sport += 1
                continue
            # A PERIOD MARKET WOULD BE FILED AS A FULL GAME. A match carries no
            # `segment`, the quote row builder adds none, and `_normalize` fills a
            # missing one with "full" -- so a matched first-half total would land
            # in the log as a full-game total at the first half's line. Refused
            # rather than mislabelled. Measured on the fleet 10-31..11-01, the only
            # segment matches were `h1->KXNCAAF1HTOTAL` (95 of 389 joins), whose
            # game lines are not captured, so this drops nothing today; it holds
            # for soccer's half markets and for NHL game lines, captured from
            # 2026-11-01.
            if segment_for_series(match.get("series")) != "full":
                segment_skipped += 1
                continue
            stamped = dict(match)
            gained = False
            for field, value in (identity_by_event.get(event_id) or {}).items():
                if not str(stamped.get(field) or "").strip():
                    stamped[field] = value
                    gained = True
            identity_stamped += int(gained)
            if stamped.get("player_name"):
                market = str(stamped.get("market") or "").strip()
                relabelled += int(book_quote_prop_market(sport, market) != market)
            by_sport.setdefault(sport, []).append(stamped)

        captured = 0
        appended_by_sport: dict[str, int] = {}
        appended_by_shard: dict[str, int] = {}
        game_line_rows = 0
        unfiled_rows = 0
        board_date = str(selected_date or "").strip()
        for sport, sport_matches in by_sport.items():
            # GAME LINES FOR SOCCER ONLY -- see `_GAME_LINE_CAPTURE_SPORTS`.
            # Soccer's venue matches are ALL game lines (h2h/totals: a club
            # is not a player), so the props-only bound discarded 51 of 51
            # matched soccer markets on 2026-09-01T23:41Z while the sport has
            # zero OddsAPI exchange rows to collide with.
            from syndicate.features.shared.odds_book_quotes import (
                sport_allows_game_line_capture,
            )

            rows = quote_rows_from_kalshi_matches(
                sport_matches,
                allow_game_lines=sport_allows_game_line_capture(sport),
                sport=sport,
            )
            if not rows:
                continue
            # THE KICKOFF DATE'S SHARD, for the sports whose OddsAPI capture
            # files there (`FOOTBALL_PROP_QUOTE_SPORTS`), because the board
            # builds each date's grid from that date's shard alone. MEASURED
            # 2026-09-10: 150 of the 261 Kalshi prop rows in NFL's 09-10 shard
            # were Sunday and Monday games whose sportsbook rows live in the
            # 09-13 / 09-14 shards, so no relabel could ever merge them -- they
            # stood alone all week as a second, self-priced copy of a bet the
            # Sunday grid already carried. A row with no known kickoff keeps
            # the board date, which is what every row got before, and is
            # counted in `unfiled=`. Every other sport keeps the board date.
            if sport in FOOTBALL_PROP_QUOTE_SPORTS:
                shards, unfiled = bucket_quote_rows_by_kickoff_date(rows)
                if unfiled:
                    shards.setdefault(board_date, []).extend(unfiled)
                    unfiled_rows += len(unfiled)
            else:
                shards = {board_date: list(rows)}
            captured_at = _now_stamp()
            for shard_date in sorted(shards):
                result = append_book_quotes(
                    sport=sport,
                    date_str=shard_date,
                    rows=shards[shard_date],
                    captured_at=captured_at,
                    # STAMP THE PROVENANCE, or the grid throws these away.
                    #
                    # `book_grid` refuses a row whose bookmaker is a direct-feed
                    # venue, to keep the 2026-08-25 "one price source per venue"
                    # invariant against OddsAPI's copy of kalshi/polymarket. A
                    # quote row carries no source field, so measured 2026-09-01
                    # that refusal could not tell THESE rows -- the venue's own
                    # prices -- from the aggregator's, and discarded both: Layer 1
                    # and the book-grid saw no exchange at all.
                    #
                    # `drop_from_grid` now asks for provenance instead of the
                    # name, and absent still means dropped, so this stamp is what
                    # actually lets a directly-observed price reach a board.
                    extra={QUOTE_SOURCE_FIELD: QUOTE_SOURCE_VENUE_DIRECT},
                )
                _n = int((result or {}).get("appended") or 0)
                captured += _n
                if _n:
                    appended_by_sport[sport] = appended_by_sport.get(sport, 0) + _n
                    shard_key = f"{sport}:{shard_date}"
                    appended_by_shard[shard_key] = appended_by_shard.get(shard_key, 0) + _n
            game_line_rows += sum(1 for r in rows if not r.get("player_name"))
        # ONE LINE, ALWAYS, INCLUDING THE ZEROES. `no_sport` and an empty
        # `by_sport` are different failures -- "the match carries no sport" and
        # "the join produced nothing" -- and a line that printed only on
        # success could not tell them apart.
        print(
            "[kalshi_odds] QUOTE_CAPTURE"
            # `sports=` LISTS SPORTS WITH MATCHES, NOT SPORTS WITH ROWS, and
            # that ambiguity cost a wrong reading on 2026-09-01: soccer sat in
            # this field for hours while contributing zero quotes, which reads
            # as working capture. `appended_by_sport` is the discriminating
            # field -- a sport present in `sports` and absent here matched and
            # wrote nothing.
            f" matches={len(matches)} sports={sorted(by_sport)}"
            f" appended={captured} appended_by_sport={appended_by_sport}"
            f" game_lines={game_line_rows} no_sport={no_sport} segment_skipped={segment_skipped}"
            # 2026-09-10's counters, so the fix's reach reads off this same line:
            # prop matches moved into their shard's vocabulary, matches that
            # gained a team or kickoff from the board, rows with no known
            # kickoff (filed under the board date), and rows appended per
            # `sport:shard` -- a Sunday game under today's date is the defect.
            f" relabelled={relabelled} identity_stamped={identity_stamped}"
            f" unfiled={unfiled_rows} shards={appended_by_shard}",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 -- instrumentation must not fail the join
        print(f"[kalshi_odds] QUOTE_CAPTURE_FAILED {type(exc).__name__}: {exc}", flush=True)


def _record_board_demand(
    rows: list[dict[str, Any]],
    *,
    selected_date: str | None = None,
) -> None:
    """Persist how many board rows each sport asked for, for the NEXT trim.

    AND WHICH DATE IT ASKED FOR, added 2026-09-09 for the same reason and by the
    same mechanism. `_trim_to_storage_bounds` runs during the REFRESH, before
    any join, so it cannot see the board's window either -- and it must not
    infer one from `today`, because `selected_date` can be forward and is
    counted in Central. Recording it here is the only place that knows.

    THE WORKING SET HAD NO NOTION OF WHICH SPORTS HAVE GAMES TODAY, and that is
    what `_sport_slot_caps` needs to fix it. The demand lives here rather than
    being passed in because this is the only place that sees the board and the
    catalogue in the same breath -- the trim runs during the REFRESH, before any
    join, so it cannot ask the question itself.

    ONE CYCLE OF LAG, ACCEPTED. The trim reads the previous join's demand. Board
    composition changes across hours, not minutes, and the flat floor underneath
    covers the one case where lag bites: a sport whose slate opens between
    cycles has no demand yet and still gets its floor.

    NEVER RAISES, and never on the write either. A demand signal is an
    optimisation; losing it costs a flat-floor cycle, while an exception here
    would cost the join that produced it.
    """
    try:
        counts: dict[str, int] = {}
        for row in rows or []:
            sport = str((row or {}).get("sport") or "").strip().lower()
            if sport:
                counts[sport] = counts.get(sport, 0) + 1
        # THE DATE IS RECORDED EVEN WHEN THE DEMAND IS EMPTY, deliberately. A
        # board whose rows carry no `sport` still tells the trim WHICH SLATE it
        # was built for, and that is the more load-bearing of the two: demand
        # only re-weights slots a sport already has a floor for, while the date
        # decides whether any of its markets are relevant at all.
        board_day = str(selected_date or "").strip()[:10]
        if len(board_day) != 10 or board_day[4] != "-" or board_day[7] != "-":
            board_day = ""
        if not counts and not board_day:
            return
        from syndicate.features.shared.refresh_state_store import read_json_file, write_json_file

        path = markets_artifact_path()
        state = read_json_file(path) or {}
        if not isinstance(state, dict):
            return
        # PER-SPORT MAX OVER A WINDOW, NOT LAST-WRITE-WINS.
        #
        # Overwriting was wrong and production showed it within two cycles.
        # `join_to_board` runs on EVERY build, and the builds alternate between
        # the full slate and a smaller future-date board:
        #
        #   20:14:31Z demand={mlb: 400, ncaaf: 42, nfl: 102, soccer: 400, wnba: 400}
        #   20:25:54Z demand={ncaaf: 42, soccer: 400}          <- 442-row build
        #             kept_by_sport={... wnba: 300}            <- back to bare floor
        #
        # A board that simply does not MENTION a sport is not evidence that the
        # sport has no demand, but last-write-wins reads it as exactly that, and
        # WNBA fell 534 -> 300 on a build that was never about WNBA.
        #
        # Max-over-window is stable against that and still DECAYS: a sport whose
        # slate ends stops appearing in new samples and ages out of the window,
        # rather than holding slots forever the way a plain merge would.
        now = time.time()
        samples = [
            sample
            for sample in (state.get("board_demand_samples") or [])
            if isinstance(sample, Mapping)
            and isinstance(sample.get("at"), (int, float))
            and (now - float(sample["at"])) <= _DEMAND_WINDOW_SECONDS
        ]
        if counts:
            samples.append({"at": now, "counts": counts})
            samples = samples[-_DEMAND_SAMPLE_LIMIT:]

        # THE DATE SAMPLES DECAY ON THE SAME CLOCK AND FOR THE SAME REASON. The
        # builds alternate between the full slate and a smaller forward-date
        # board, so last-write-wins would hand the trim a window that flips
        # every few minutes -- which is the rotation this whole fix exists to
        # stop, reintroduced in the plumbing. A UNION over the window, ageing
        # out, is stable and still lets a finished slate fall away.
        #
        # LIMIT IS SEPARATE from the demand samples' 12: this list holds one
        # entry per BUILD, and a 6h window at ~3min per build is ~120 of them.
        # Bounded well above that so a busy hour cannot silently evict the
        # forward date the board is about to ask for again.
        date_samples = [
            sample
            for sample in (state.get("board_date_samples") or [])
            if isinstance(sample, Mapping)
            and isinstance(sample.get("at"), (int, float))
            and (now - float(sample["at"])) <= _DEMAND_WINDOW_SECONDS
        ]
        if board_day:
            date_samples.append({"at": now, "date": board_day})
        date_samples = date_samples[-_DATE_SAMPLE_LIMIT:]
        state["board_date_samples"] = date_samples

        # THE BOARD'S GAME LINES, for the per-series cap's next tick -- see
        # `PRECAP_BOARD_LINE_ADJACENT_POINTS`. Recorded ONLY with the flag on,
        # so the document is byte-identical with it off, and its size is printed
        # because it rides in a document measured at 7.0MB of an 8MB ceiling.
        line_note = ""
        if precap_board_lines_enabled():
            import json

            prior_lines = state.get("board_line_demand")
            state["board_line_demand"] = merge_board_line_demand(
                prior_lines if isinstance(prior_lines, Mapping) else None,
                board_line_entries(rows),
                now=now,
            )
            line_note = (
                f" line_events={len(state['board_line_demand'])}"
                f" line_bytes={len(json.dumps(state['board_line_demand'], separators=(',', ':'), default=str))}"
            )

        merged: dict[str, int] = {}
        for sample in samples:
            for sport, value in (sample.get("counts") or {}).items():
                try:
                    merged[sport] = max(merged.get(sport, 0), int(value))
                except (TypeError, ValueError):
                    continue

        state["board_demand_samples"] = samples
        state["board_demand"] = merged
        state["board_demand_at"] = _now_stamp()
        write_json_file(path, state)
        print(
            f"[kalshi_odds] BOARD_DEMAND seen={dict(sorted(counts.items()))}"
            f" merged={dict(sorted(merged.items()))} samples={len(samples)}"
            # THE WINDOW THE NEXT TRIM WILL USE. Printed beside the demand it
            # travels with, because a `dates=[]` here is what `TRIM_SELECT
            # board_dates=[]` means one tick later -- and that is the difference
            # between the trim reading the board and the trim guessing.
            f" date={board_day or None}"
            f" dates={board_dates_from_state(state)}"
            f"{line_note}",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 -- an optimisation must not cost the join
        print(f"[kalshi_odds] BOARD_DEMAND_FAILED {type(exc).__name__}: {exc}", flush=True)
