"""Precompute the Layer 1 book grid on the worker so web can serve it (`#322`).

WHY THIS EXISTS, IN ONE MEASUREMENT. `/api/board/book-grid` pivoted the raw
`book_quotes` shard on the request path. Measured 2026-08-10:

    MLB shard, 2026-08-09      217,439,783 bytes  (207 MB)
    resident cost              x6.3 = ~1,300 MB, never returned to the OS
    web container              2,048 MB, ~426 MB baseline
                               ~1,726 MB against a measured lethal ~1,548 MB

ONE read is fatal. Web OOM-killed twice that evening, once on the user's own
session and once on a diagnostic. The endpoint also took 22.2 seconds and
returned 2.69 MB for 300 rows.

The shard doubled from the ~90 MB the old comments record because book coverage
went from ~11 books to 44 (Pinnacle for de-vigging, plus exchanges). That is a
GOOD change -- price shopping is worth a measured +2.79 ROI points -- and it is
exactly why the pivot cannot live on a 2 GB web process. `CLAUDE.md`'s rule was
already explicit: workers compute, web reads artifacts.

WHAT IS PERSISTED, AND WHAT IS DELIBERATELY NOT
-----------------------------------------------
`summary` is computed over the WHOLE grid before any bound, so coverage numbers
describe the real surface. `rows` is bounded, because the artifact has to cross
a service boundary and an unbounded one reintroduces the problem one layer over
-- a 207 MB shard can pivot into more grid than any transport here will carry.
`rows_total` and `rows_truncated` say when that happened, so a thin board is
attributable rather than mysterious. A silent truncation would read as "the
grid only has this much", which is the failure this whole file exists to stop.

ENRICHMENT IS PART OF THE ARTIFACT, NOT OF THE VIEW (`#328`)
------------------------------------------------------------
A raw grid is prices with nothing to judge them against. The three
`board_enrichment` steps -- game state, projections, margin model -- are what
make it a board, and this builder runs all three.

It did not, when it shipped. `#323` moved the pivot here and web began serving
the artifact from an early branch that skipped the `_attach_*` calls the
live-pivot path still made, so the board silently lost Proj, Edge, Date, Game
and one-sided Fair. Nothing failed; the columns were simply never populated, and
a blank column reads as "the model has no opinion" rather than "nobody asked
it". The cost of getting this wrong is not an error, it is a board that looks
complete and is not -- which is the same shape as the truncation problem above,
and the reason both are handled in this file rather than at the view.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from syndicate.features.shared.book_grid import (
    book_grid_summary,
    build_book_grid,
    freshest_rows_for_grid,
)
from syndicate.features.shared.book_grid_quote_read import incremental_read_enabled, read_grid_quote_rows
from syndicate.features.shared.odds_book_quotes import (
    book_quotes_path,
    iter_book_quotes,
    read_quote_last_seen,
)
from syndicate.features.shared.refresh_state_store import data_root

# Bounded on purpose. The endpoint's own max is 2000 and its default is 300, so
# this carries more than any single request can show while staying a file a
# service boundary will actually move.
#
# RAISED 1500 -> 6000 on 2026-08-10, because the original figure came from a
# guess and the guess was 3.4x wrong. It assumed ~9 KB per grid row. Measured by
# building this artifact from the complete production shard for 2026-08-09
# (478,782 quote rows, a 15-game MLB slate at 44 books):
#
#   full grid   5,547 rows   14,494,552 bytes   ->  2,613 bytes/row
#     cap 1500    6.68 MB   keeps  27.0%   <- what shipped, discarding 4,047 rows
#     cap 3000    9.83 MB   keeps  54.1%
#     cap 6000   13.82 MB   keeps 100.0%
#
# So the deployed bound was throwing away 73% of a real day's board while
# reporting `rows_truncated` correctly and nobody reading it. The slice is at
# least PROPORTIONAL -- it kept 336 of 1,251 segment rows (26.9%) against
# 1500/5547 (27.0%) -- so it was not silently dropping whole categories, which
# is the failure this could have been and was not.
#
# 6000 is sized to hold a complete day of the largest slate measured, with the
# truncation signal left intact rather than raised until it can never fire: a
# busier day SHOULD still report `rows_truncated` rather than pretend.
#
# Safe at this size on both transports, checked rather than assumed:
#   - written with os.replace to disk, NOT through write_json_file, so the
#     8,388,608-byte keyvalue ceiling does not apply to it
#   - 13.8 MB is above _PUBLISH_STREAM_MIN_BYTES (4 MB), so it crosses on the
#     streamed publish path and never takes ops.py's three-resident-copy JSON
#     envelope
BOOK_GRID_ARTIFACT_MAX_ROWS = 6000

# PER-SPORT OVERRIDE AND A PER-KIND RESERVE, BOTH DEFAULT-OFF (props census,
# 2026-12-06). Measured that day by execution's census: soccer's grid held
# 9,506 rows, so the 6,000 cap cut 3,506 (37%), and NBA lost 399. Because the
# grid is sorted by `-books_quoting` before the slice, PROPS ARE CUT FIRST:
# they are quoted by fewer books than game lines.
#
# This bound is a FILE-SIZE bound (~2.6 KB/row, see above), not a board-memory
# bound: the pivot and the enrichment above already run on the FULL grid. So
# raising it per sport costs the JSON write and web's read of the file, which
# is what the load must measure (artifact bytes, web RSS, `rows_truncated`).
#
#   SYNDICATE_BOOK_GRID_MAX_ROWS_<SPORT>   e.g. ..._SOCCER=10000
#   SYNDICATE_BOOK_GRID_MAX_ROWS           every sport without its own key
#   SYNDICATE_BOOK_GRID_KIND_RESERVE       rows per `kind` kept ahead of the
#                                          books_quoting fill when truncating
#
# ABSENT == TODAY, BYTE-IDENTICAL: no key means 6000 and no reserve, so the
# slice is exactly `grid[:6000]`. A malformed or non-positive value falls back
# to the default instead of emptying or uncapping the board, and a value above
# BOOK_GRID_ARTIFACT_MAX_ROWS_CEILING is clamped there: an uncapped soccer grid
# is ~20,000 rows (~52 MB), which the streamed publish path was never sized for.
BOOK_GRID_ARTIFACT_MAX_ROWS_CEILING = 15000


def _positive_int_env(name: str) -> int | None:
    raw = str(os.environ.get(name) or "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def book_grid_max_rows(sport: str) -> int:
    """The row cap for one sport's artifact. Absent env -> 6000."""
    slug = str(sport or "").strip().upper()
    value = (_positive_int_env(f"SYNDICATE_BOOK_GRID_MAX_ROWS_{slug}") if slug else None)
    if value is None:
        value = _positive_int_env("SYNDICATE_BOOK_GRID_MAX_ROWS")
    if value is None:
        return BOOK_GRID_ARTIFACT_MAX_ROWS
    return min(value, BOOK_GRID_ARTIFACT_MAX_ROWS_CEILING)


def book_grid_kind_reserve() -> int:
    """Rows per `kind` held ahead of the fill when truncating. Absent -> 0 (off)."""
    return _positive_int_env("SYNDICATE_BOOK_GRID_KIND_RESERVE") or 0


def bound_grid_rows(grid: list[dict[str, Any]], max_rows: int, *, kind_reserve: int = 0) -> list[dict[str, Any]]:
    """Slice the sorted grid to `max_rows`. Pure, so it is testable.

    With `kind_reserve == 0` this is exactly `grid[:max_rows]`, which is what
    keeps the default byte-identical.

    With a reserve, each `kind` first keeps its own top `kind_reserve` rows
    (in grid order, i.e. its most-quoted rows), then the remaining slots fill
    in grid order as before. The output keeps GRID ORDER: readers anchor on
    row order (see the `#331` note in `_build_book_grid_artifact`), so the
    selection changes which rows survive but never how they are ordered.
    If the reserves alone exceed `max_rows`, the cap still wins: reserves are
    taken round-robin-free in grid order until the cap is reached.
    """
    cap = max(1, int(max_rows))
    if len(grid) <= cap or kind_reserve <= 0:
        return grid[:cap]
    keep: set[int] = set()
    per_kind: dict[str, int] = {}
    for index, row in enumerate(grid):
        if len(keep) >= cap:
            break
        kind = str((row or {}).get("kind") or "")
        if per_kind.get(kind, 0) < kind_reserve:
            per_kind[kind] = per_kind.get(kind, 0) + 1
            keep.add(index)
    for index in range(len(grid)):
        if len(keep) >= cap:
            break
        keep.add(index)
    return [grid[index] for index in sorted(keep)]

# 1 -> 2 (#328): rows now carry `game`/`projection`/`modelled_fair`, and the
# payload carries the three coverage dicts plus `market_kinds`.
#
# THE VERSION IS LOAD-BEARING BECAUSE THE TWO SERVICES DEPLOY INDEPENDENTLY.
# `#320` is the standing lesson: the worker wrote a board-snapshot format web
# could not read, from 00:16Z, silently, with no signal on either side. Here the
# window is smaller but real -- web ships the new reader while refresh-worker is
# still writing v1 for up to one build interval (600s), and on a cancelled
# worker deploy it can be much longer, since a cancelled deploy restarts the
# worker onto the OLD commit and neither the deploys API nor the events API says
# so.
#
# So web must not read "v1" as "this slate has no projections". A missing
# enrichment and an absent one are different facts and must not render the same
# way -- see `enriched` / `enrichment_state` in the endpoint.
BOOK_GRID_ARTIFACT_VERSION = 2


def book_grid_artifact_path(sport: str, date_str: str) -> Path:
    slug = str(sport or "").strip().lower()
    return (
        data_root()
        / f"{slug}_source"
        / "data"
        / "book_grid"
        / f"book_grid_{str(date_str).strip()}.json"
    )


def score_block_for_grid(
    grid: Any, *, sport: str, date_str: str, segment_actuals: Any = None
) -> dict[str, Any]:
    """The `live_gameline_score` payload block. NEVER RAISES.

    `segment_actuals` is the `live_gameline_score.SegmentActualLookup` hook
    for rows whose `segment` is not the full game. None -- the default and
    the only thing the board build passes today -- means such rows are
    reported UNMEASURED rather than graded against the full-game final.

    EXTRACTED SO ITS BRANCHES ARE TESTABLE. This was inline in
    `build_book_grid_artifact`, which cannot run without a source bundle -- so
    the only way to see what a PREGAME board publishes was to read production.
    That is exactly how the missing capability stamp below survived a deploy.

    Three branches, and ALL THREE carry `scorer_capabilities()`:
      * no finals on the grid -- the normal mid-slate state, not a failure;
      * finals present -- the real score;
      * an exception -- reported in the payload, because the board is the
        product and this is instrumentation.
    """
    live_gameline_score: dict[str, Any] = {"enabled": False, "reason": "not_attempted"}
    # STAMPED ONTO EVERY BRANCH BELOW, INCLUDING THE FAILURE ONES.
    #
    # Measured 2026-09-01T16:56:16Z, 56s after the staleness gate went live: a
    # pregame board took the `no_final_games_on_this_grid` branch, which
    # hand-built its dict and carried none of the scorer's own identity. The
    # served block was exactly ['enabled', 'finals_index', 'games_with_outcome',
    # 'reason'] -- so "shipped and had nothing to score" and "did not ship" were
    # the same null, and the deploy could not be verified until a game finished.
    #
    # These are CONSTANTS. They need no records, no finals and no slate, so
    # there was never a reason for them to be conditional on having a sample.
    # Bound OUTSIDE the try: `{}` here means the IMPORT failed, which is a
    # different and honest answer rather than a missing one.
    caps: dict[str, Any] = {}
    try:
        from syndicate.features.shared.live_gameline_ledger import ledger_path, read_records
        from syndicate.features.shared.live_gameline_score import (
            build_final_scores_index,
            finals_from_scores,
            score_ledger_records,
            scorer_capabilities,
        )

        caps = scorer_capabilities()

        # `sport` IS LOAD-BEARING HERE, not decoration: it decides whether a
        # level final is a draw (a real "home did not win") or a corrupt row.
        # Passing nothing is what made soccer's score exclude 17-38% of its
        # matches -- see `build_finals_index`. `finals_diag` rides along on the
        # payload so that exclusion can never again be invisible.
        finals_diag: dict[str, Any] = {}
        # ONE walk of the grid. The scores are what totals and spreads are
        # scored on (contract 3); the home-won view h2h uses is derived
        # from them, so the two can never disagree on which finals exist.
        final_scores = build_final_scores_index(grid, sport=sport, diagnostics=finals_diag)
        finals = finals_from_scores(final_scores)
        if not finals:
            # No final game on this grid is the NORMAL state mid-slate, and it
            # is not a failure. Saying so keeps it distinct from a scorer that
            # ran and found the model worthless.
            live_gameline_score = {"enabled": True, "reason": "no_final_games_on_this_grid",
                                   "games_with_outcome": 0, "finals_index": finals_diag,
                                   **caps}
        else:
            records = read_records(ledger_path(sport, date_str))
            # `caps` first: where `score_ledger_records` reports the same key it
            # is the authority, because it actually ran.
            live_gameline_score = {"enabled": True, **caps,
                                   **score_ledger_records(
                                       records, finals,
                                       final_scores=final_scores,
                                       segment_actuals=segment_actuals,
                                   ),
                                   "finals_index": finals_diag}
            # SEGMENT ROWS, SCORED ALONE (lane gameline-spread-total-scoring,
            # 2026-09-28). The call above stays byte-identical so first5 h2h can
            # never pour into the full-game series history.jsonl pools; see
            # `live_gameline_segment_actuals.segment_score_blocks`. MLB only; it
            # never raises, and reads StatsAPI `/linescore` once per FINAL game.
            from syndicate.features.mlb.live_gameline_segment_actuals import (
                segment_score_blocks,
            )

            segments = segment_score_blocks(records, finals, final_scores, grid=grid,
                                            sport=sport, segment_actuals=segment_actuals)
            if segments is not None:
                live_gameline_score["segments"] = segments
    except Exception as exc:  # pragma: no cover - instrumentation must not break the board
        live_gameline_score = {"enabled": True, "error": f"{type(exc).__name__}: {exc}"[:200],
                               **caps}
    return live_gameline_score


LIVE_GAMELINE_BUILD_TAG = "[book_grid] LIVE_GAMELINE_BUILD"
# Below the ~1,200 chars at which Render's logs API cut a payload on 2026-09-02
# (`learnings.md`: the visible half read all zeros and was published as fact).
LIVE_GAMELINE_BUILD_MAX_CHARS = 1000


def _log_token(value: Any, limit: int = 80) -> str:
    """One whitespace-free token, so a reason with spaces cannot split a field."""
    text = re.sub(r"\s+", "_", str(value if value is not None else "")).strip("_")
    return text[:limit] or "none"


def _log_count(value: Any) -> str:
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return "na"


def _log_dict(value: Any) -> str:
    try:
        text = json.dumps(value if isinstance(value, Mapping) else {},
                          sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        text = "{}"
    return re.sub(r"\s+", "_", text)


def live_gameline_build_line(
    sport: Any, date_str: Any, grid: Any, coverage: Any, ledger: Any
) -> str:
    """The one per-build log line for the live-gameline attach and ledger write.

    WHY THIS LINE EXISTS. Measured 2026-09-14 on MLB 2026-09-12: the score capped
    at 5 of 15 games with every final present. The ledger held `segment=full`
    rows from only 4 of 139 builds, while refresh-worker's layer2 join logged
    full-game `live_mc` projections for 1-9 games. This build's `live_gamelines`
    and `live_gameline_ledger` counters ride the artifact, which the NEXT build
    overwrites, and nothing printed them -- so the hop between "the join had a
    projection" and "the ledger wrote a row" could not be read after the fact.
    Lane `book-grid-gameline-ledger-log`.

    `full_games` is the number that was missing: distinct GAMES with a
    full-game projection attached on THIS build's grid. Rows are not games (one
    game carries h2h, spreads and totals), and first5 rows never count.

    MACHINE-READ, so its shape is the contract (`learnings.md` 2026-09-06): each
    name once, whitespace-free values, dict-valued fields LAST. When the line
    would exceed `LIVE_GAMELINE_BUILD_MAX_CHARS`, the widest dicts are dropped
    and COUNTED in `clipped` -- the scalars are never the casualty.

    Pure and NEVER RAISES: the board is the product and this is instrumentation.
    """
    try:
        from syndicate.features.shared.live_gameline_join import REFUSAL_KEY
        from syndicate.features.shared.live_gameline_ledger import segment_label

        cov = coverage if isinstance(coverage, Mapping) else {}
        led = ledger if isinstance(ledger, Mapping) else {}
        attached: dict[str, int] = {}
        refused: dict[str, int] = {}
        full_games: set[str] = set()
        for row in grid if isinstance(grid, (list, tuple)) else ():
            if not isinstance(row, Mapping):
                continue
            seg = segment_label(row)
            lg = row.get("live_gameline")
            if isinstance(lg, Mapping):
                attached[seg] = attached.get(seg, 0) + 1
                if seg == "full":
                    game = str(lg.get("game_pk") or row.get("event_id") or "").strip()
                    if game:
                        full_games.add(game)
            elif row.get(REFUSAL_KEY):
                refused[seg] = refused.get(seg, 0) + 1

        if cov.get("error"):
            error = _log_token(cov.get("error"))
        elif led.get("error"):
            error = "ledger:" + _log_token(led.get("error"))
        else:
            error = "none"

        scalars = [
            ("sport", _log_token(sport)),
            ("date", _log_token(date_str)),
            ("index", _log_count(cov.get("index_size"))),
            ("seg_index", _log_count(cov.get("segment_index_size"))),
            ("considered", _log_count(cov.get("rows_live_gameline_considered"))),
            ("projected", _log_count(cov.get("rows_live_gameline_projected"))),
            ("priceable", _log_count(cov.get("rows_live_gameline_priceable"))),
            ("withheld", _log_count(cov.get("rows_live_gameline_withheld"))),
            ("full_games", str(len(full_games))),
            ("candidates", _log_count(led.get("candidates"))),
            ("written", _log_count(led.get("written"))),
            ("skipped_unchanged", _log_count(led.get("skipped_unchanged"))),
            ("truncated_build", _log_count(led.get("truncated_build_cap"))),
            ("truncated_file", _log_count(led.get("truncated_file_cap"))),
            ("error", error),
        ]
        dicts = [
            ("attached_by_segment", _log_dict(attached)),
            ("refused_by_segment", _log_dict(refused)),
            ("written_by_segment", _log_dict(led.get("written_by_segment"))),
            ("skipped_by_segment", _log_dict(led.get("skipped_unchanged_by_segment"))),
            ("withheld_by_reason", _log_dict(cov.get("withheld_by_reason"))),
            ("index_why", _log_dict(cov.get("index_diagnostics"))),
        ]

        def _render(kept: list[tuple[str, str]], clipped: int) -> str:
            head = scalars + ([("clipped", str(clipped))] if clipped else [])
            return " ".join([LIVE_GAMELINE_BUILD_TAG] + [f"{k}={v}" for k, v in head + kept])

        kept = list(dicts)
        line = _render(kept, 0)
        while len(line) > LIVE_GAMELINE_BUILD_MAX_CHARS and kept:
            widest = max(range(len(kept)), key=lambda i: len(kept[i][1]))
            kept.pop(widest)
            line = _render(kept, len(dicts) - len(kept))
        return line[:LIVE_GAMELINE_BUILD_MAX_CHARS]
    except Exception as exc:
        return (f"{LIVE_GAMELINE_BUILD_TAG} sport={_log_token(sport)} "
                f"date={_log_token(date_str)} error=line_failed:{type(exc).__name__}")


# A KICKOFF THAT MOVES ACROSS A DATE LEAVES A GHOST IN THE OLD SHARD.
#
# The quote log is sharded by the CENTRAL kickoff date
# (`odds_book_quotes.kickoff_shard_date`), so when OddsAPI revises a start time
# across midnight Central, new quotes go to the new date's shard and the old
# shard keeps the old ones forever. Its grid still pivots them into a row: the
# superseded `commence_time` and prices frozen at the last look before the move.
#
# MEASURED on the fleet 2026-10-20 ~21:55Z, NCAAF `Iowa @ Minnesota`
# (event 6dab7d3b...): placeholder kickoff `2026-10-24T04:00Z` (23:00 CT on the
# 23rd) until 10-17 18:32Z, then `19:30Z` on the 24th. `book_grid_2026-10-23`
# still served it at 04:00Z with FanDuel -182 from 10-15, marked
# `servable: True` and "+8.21 pts better than the 3-book consensus" -- while
# the 24th's grid had the same game at -240 / +2.37 from 21 fresh books.
# `layer1_board.merge_grid_rows_across_dates` already de-duplicates the two on
# the Layer-1 board, but only there: `ncaaf/picks.py` keeps the LARGEST edge
# per bet across the week's grids (so the ghost wins), and
# `venue_odds_loop.all_game_line_rows` reads one date's grid at a time.
# Removing it HERE fixes every reader at once.
#
# WHAT COUNTS AS MOVED: the event's newest look in THIS shard is old
# (`_MOVED_KICKOFF_QUIET_SECONDS`), its kickoff here is still ahead AND falls on
# this shard's own Central date, AND another date's shard has looked at the same
# event MORE RECENTLY. All four. Absence
# elsewhere never drops a row -- a quiet market is not a moved one -- and the
# neighbour sidecars are read only when a candidate exists, so an ordinary build
# opens no extra file.
_MOVED_KICKOFF_QUIET_SECONDS = 6 * 3600
_MOVED_KICKOFF_SPAN_DAYS = 7
_MOVED_KICKOFF_ENV = "SYNDICATE_BOOK_GRID_DROP_MOVED_KICKOFF"


def _moved_kickoff_drop_enabled() -> bool:
    """Default ON. `off` keeps the rows but still counts them (emergency revert)."""
    return str(os.environ.get(_MOVED_KICKOFF_ENV) or "").strip().lower() not in {"0", "off", "false", "no"}


def _parse_utc(text: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(text or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def drop_events_moved_to_another_date(
    grid: list[dict[str, Any]],
    *,
    sport: str,
    date_str: str,
    last_seen: Mapping[str, str] | None,
    now: datetime | None = None,
    read_last_seen: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Drop the rows of every event whose kickoff moved to another date's shard.

    Returns the kept rows and a counter block. Never raises: on any failure the
    grid is returned unchanged with the error named in the counters.
    """
    from datetime import date as _date, timedelta

    from syndicate.features.shared.odds_book_quotes import _KEY_FIELDS, kickoff_shard_date

    reader = read_last_seen or read_quote_last_seen
    enabled = _moved_kickoff_drop_enabled()

    # SOCCER'S OLD UTC SHARD (lane evening-utc-date-split). While
    # SYNDICATE_SOCCER_QUOTE_SHARD_CENTRAL is on, soccer quotes file by the Central
    # kickoff day. A match quoted before the switch also has rows in its UTC-day
    # shard, and that shard filed them by their own (UTC) kickoff, so they are a
    # moved kickoff, not a forward game captured under the slate date. Without
    # this they would stay in the UTC-day grid at their last pre-switch prices.
    # Off: never true, so the rule is unchanged.
    from syndicate.features.shared.soccer_quote_shard import (
        soccer_quote_shard_central_enabled,
        utc_shard_date,
    )

    soccer_central = str(sport).strip().lower() == "soccer" and soccer_quote_shard_central_enabled()

    def legacy_utc_shard(row: Mapping[str, Any]) -> bool:
        return soccer_central and utc_shard_date(row) == str(date_str).strip()
    counters: dict[str, Any] = {
        "enabled": enabled,
        "candidates": 0,
        "events_moved": 0,
        "rows_dropped": 0,
        "neighbour_dates_read": 0,
        "sample": [],
    }
    try:
        now = now or datetime.now(timezone.utc)
        event_field = _KEY_FIELDS.index("event_id")

        def _event_of(key: str) -> str:
            parts = str(key).split("|")
            return parts[event_field] if len(parts) > event_field else ""

        own_look: dict[str, datetime] = {}
        for key, stamp in (last_seen or {}).items():
            event_id = _event_of(key)
            look = _parse_utc(stamp)
            if event_id and look is not None and (event_id not in own_look or look > own_look[event_id]):
                own_look[event_id] = look

        candidates: dict[str, datetime] = {}
        for row in grid:
            event_id = str(row.get("event_id") or "").strip()
            if not event_id or event_id in candidates:
                continue
            kickoff = _parse_utc(row.get("commence_time"))
            look = own_look.get(event_id)
            if kickoff is None or look is None or kickoff <= now:
                continue
            # ONLY A ROW THIS SHARD FILED BY ITS OWN KICKOFF. A past slate's grid
            # can hold forward games captured under the slate date (NFL and
            # soccer on 10-18/10-19); those are that day's view, not a moved
            # kickoff. Replayed on the fleet without this: 28 NFL and 154 soccer
            # events dropped from past grids, none of them a move.
            if kickoff_shard_date(row) != str(date_str).strip() and not legacy_utc_shard(row):
                continue
            if (now - look).total_seconds() > _MOVED_KICKOFF_QUIET_SECONDS:
                candidates[event_id] = look
        counters["candidates"] = len(candidates)
        if not candidates:
            return grid, counters

        anchor = _date.fromisoformat(str(date_str).strip())
        moved: dict[str, tuple[str, datetime]] = {}
        for offset in range(1, _MOVED_KICKOFF_SPAN_DAYS + 1):
            for other in (anchor + timedelta(days=offset), anchor - timedelta(days=offset)):
                other_seen = reader(sport, other.isoformat()) or {}
                if not other_seen:
                    continue
                counters["neighbour_dates_read"] += 1
                for key, stamp in other_seen.items():
                    event_id = _event_of(key)
                    if event_id not in candidates:
                        continue
                    look = _parse_utc(stamp)
                    if look is None or look <= candidates[event_id]:
                        continue
                    if event_id not in moved or look > moved[event_id][1]:
                        moved[event_id] = (other.isoformat(), look)
            if len(moved) == len(candidates):
                break

        counters["events_moved"] = len(moved)
        kept: list[dict[str, Any]] = []
        for row in grid:
            event_id = str(row.get("event_id") or "").strip()
            if event_id in moved:
                counters["rows_dropped"] += 1
                if enabled:
                    continue
            kept.append(row)
        for event_id, (other_date, stamp) in sorted(moved.items())[:5]:
            sample_row = next((r for r in grid if str(r.get("event_id") or "").strip() == event_id), {})
            counters["sample"].append(
                {
                    "event_id": event_id,
                    "away_team": sample_row.get("away_team"),
                    "home_team": sample_row.get("home_team"),
                    "stale_commence_time": sample_row.get("commence_time"),
                    "last_look_here": candidates[event_id].isoformat(),
                    "moved_to": other_date,
                    "last_look_there": stamp.isoformat(),
                }
            )
        return (kept if enabled else grid), counters
    except Exception as exc:  # instrumentation-grade guard: the grid is the product
        counters["error"] = f"{type(exc).__name__}: {exc}"
        return grid, counters


def moved_kickoff_line(sport: str, date_str: str, counters: Mapping[str, Any]) -> str:
    """UNCONDITIONAL, including the zero: a guard that prints only when it fires is unreadable."""
    sample = [
        f"{s.get('away_team')} @ {s.get('home_team')} {s.get('stale_commence_time')}->{s.get('moved_to')}"
        for s in counters.get("sample") or ()
    ]
    return (
        f"[book_grid_artifact] MOVED_KICKOFF_ROWS_DROPPED sport={sport} date={date_str}"
        f" enabled={counters.get('enabled')} candidates={counters.get('candidates')}"
        f" events_moved={counters.get('events_moved')} rows={counters.get('rows_dropped')}"
        f" neighbour_dates_read={counters.get('neighbour_dates_read')}"
        f" error={counters.get('error')!r} sample={sample}"
        " -- events whose kickoff moved to another date's shard"
    )


def build_book_grid_artifact(
    sport: str, date_str: str, *, max_rows: int | None = None
) -> dict[str, Any] | None:
    """Pivot the shard and return the artifact payload. WORKER-SIDE ONLY.

    Returns None when there is no shard for this sport/date -- an absent shard
    is not an empty grid, and writing an empty artifact would make the two
    indistinguishable to every reader.

    The build runs inside a per-build lookup scope (todo #790,
    `build_lookup_scope`): lookups the enrichment asks once per row -- the NBA
    season phase and the NBA game and prop book-blend weights -- are resolved
    once per build. Measured 2026-11-13: 135,090 of one NBA build's 137,279
    stat-like calls were those three, each one a GIL hand-off to the board loop.
    """
    from syndicate.features.shared.build_lookup_scope import lookup_scope

    if max_rows is None:
        max_rows = book_grid_max_rows(sport)
    with lookup_scope():
        return _build_book_grid_artifact(sport, date_str, max_rows=max_rows)


def _build_book_grid_artifact(sport: str, date_str: str, *, max_rows: int) -> dict[str, Any] | None:
    path = book_quotes_path(sport, date_str)
    if not path.is_file():
        return None
    try:
        shard_bytes = path.stat().st_size
    except OSError:
        shard_bytes = 0

    # STREAMED AND REDUCED, not read whole (`#331`). `read_book_quotes` returns
    # and caches every parsed row: measured 2026-08-09, that is 478,782 dicts
    # and a 1,216MB peak for the MLB shard. This worker plateaus at 2.65-2.70GB
    # of 4GB, so the whole-shard pivot does not fit in its headroom -- and this
    # tick runs every 10 minutes.
    #
    # `freshest_rows_for_grid` collapses the change log to the rows the pivot can
    # still use, which is PROVEN byte-identical against the full path on the
    # complete 217MB production shard (tests/test_book_grid.py). 155MB peak,
    # 41,233 rows kept of 478,782.
    #
    # The equivalence tests are not ceremony: two earlier attempts at this
    # reduction permuted 2,006 of 5,547 rows and re-anchored 972, at IDENTICAL
    # total byte length, and neither was visible in any count, size or summary
    # check. `build_book_grid` anchors on the first row carrying a given
    # canonical line, so the pivot's output depends on row ORDER -- anything
    # that touches it must be compared grid-to-grid, not by totals.
    #
    # INCREMENTAL SINCE todo #790 (2026-11-15). That one pass re-read the whole day on every build, and the day
    # grows: NCAAF's build went 8 s -> 30 s on 11-14 as its shard went 300k -> 776k lines, grid flat at ~5,000
    # rows. `read_grid_quote_rows` keeps each shard's reduce between builds and parses only the lines appended
    # since the last one -- the same rows, in the same order, checked against this one-pass read on the same
    # bytes every half hour. The one-pass read stays here as the off path
    # (`SYNDICATE_BOOK_GRID_INCREMENTAL_READ=0`) and as the seam the enrichment tests feed rows through.
    if incremental_read_enabled():
        rows, raw_quote_rows = read_grid_quote_rows(sport, date_str)
    else:
        raw_quote_rows = 0

        def _counted() -> Any:
            nonlocal raw_quote_rows
            for row in iter_book_quotes(sport, date_str):
                raw_quote_rows += 1
                yield row

        rows = freshest_rows_for_grid(_counted())
    if not rows:
        return None
    try:
        last_seen = read_quote_last_seen(sport, date_str)
    except Exception:
        last_seen = {}

    grid = build_book_grid(rows, last_seen=last_seen)
    grid, moved_kickoff = drop_events_moved_to_another_date(
        grid, sport=sport, date_str=date_str, last_seen=last_seen
    )
    print(moved_kickoff_line(sport, date_str, moved_kickoff), flush=True)

    # ENRICHMENT, and the reason it is HERE rather than at serve time (#328).
    #
    # `#323` moved the pivot to this worker and web now returns the artifact from
    # an early branch, BEFORE the three `_attach_*` calls the live-pivot path
    # still makes. So the moment the artifact existed, the served board lost
    # every field these produce -- measured on production 2026-08-10 16:5xZ, a
    # served MLB row carried no `game`, no `projection` and no `modelled_fair`,
    # which is Proj, Edge, Date, Game blank on every row of `/market-board/books`
    # and Fair blank on the 441 one-sided rows the margin model exists for.
    #
    # This is `board_enrichment`'s own defect recurring one layer over. Its
    # module docstring records the first instance verbatim -- `layer2_shortlist`
    # built a grid with `read_book_quotes` -> `build_book_grid` and called none
    # of them -- and states the rule that was supposed to prevent the second:
    # "one rule, one place: both the endpoint and the worker now call these". A
    # THIRD producer of grids appeared and inherited neither the calls nor the
    # rule. Any future grid producer must call these three; there is no cheaper
    # way to say it than in the file that builds the grid.
    #
    # Run against the FULL grid, before the bound, for the same reason `summary`
    # is: `build_margin_profile` measures this slate's holds from its two-sided
    # markets, so profiling the truncated slice would fit the model to whatever
    # happened to survive the cut.
    from syndicate.features.shared.board_enrichment import (
        attach_game_state,
        attach_live_game_state_from_lens,
        attach_live_gamelines_for_sport,
        attach_live_projections_for_sport,
        attach_margin_model,
        attach_projections,
    )

    # Same order as the serve-time path, deliberately: projections read rows that
    # game state has already stamped, and the margin model must run last so it
    # only fills rows that still have no fair value.
    game_state_coverage = attach_game_state(grid, sport=sport, selected_date=date_str)
    # BEFORE the projections, and that ordering is the point (`#413`).
    # `live_edge_policy` decides whether a row may carry an edge by reading
    # `game.state`, so correcting the state afterwards would leave a settled
    # game's edges standing on the board -- the correction has to land while it
    # can still change an answer, not after.
    lens_state_coverage = attach_live_game_state_from_lens(grid, sport=sport, selected_date=date_str)
    projection_coverage = attach_projections(grid, sport=sport, selected_date=date_str)
    # LIVE TIER, AFTER the pregame one and deliberately not instead of it
    # (`#350`). `attach_projections` reads the pregame `daily_summary`, so every
    # row on an in-progress game carried a model that does not know the score --
    # and `live_edge_policy` therefore withheld its edge. Measured 2026-08-10: 4
    # live MLB games, 862 projected rows, ZERO with an edge, while MLB's live
    # re-sim was producing `liveProjection` for those same games on
    # live-odds-worker. The board read one artifact and the sim wrote another.
    #
    # This overlays the live number ONLY on rows whose game the board says is
    # live, marks them `live_aware`, and the policy then allows their edge. A
    # pregame row is untouched, and a row the join misses keeps its suppression
    # rather than silently gaining a pregame-derived edge.
    #
    # Reads the PUBLISHED snapshot and never triggers the re-sim -- that is
    # `refuse_if_compute_in_request_path` territory and belongs on the live
    # worker's tick.
    live_projection_coverage = attach_live_projections_for_sport(grid, sport=sport, selected_date=date_str)
    # GAME LINES, after the prop live tier and separate from it (Drop 3).
    # `attach_live_projections_for_sport` above is prop-shaped end to end -- its
    # input is `liveModelProbOver` on prop rows and its counter is
    # `rows_live_edged`. Game-line rows (`kind: "game"`, `market: "h2h"`) were
    # never in its scope, so every live moneyline carried a PREGAME win
    # probability and was suppressed by `live_edge_policy` for exactly that.
    #
    # This joins the same live re-sim's `homeWinProb` -- already published on the
    # snapshot's `gameLens` lanes as `source: "live_mc"` -- and prices it ONLY
    # when the edge clears the estimator's own noise. At 120 sims that bar is
    # ~9.1 points at p=0.5, so most rows are refused BY NAME rather than
    # published as noise (recorded decision, spec 8.1: publish, refuse to price).
    live_gameline_coverage = attach_live_gamelines_for_sport(grid, sport=sport, selected_date=date_str)
    # PERSIST the edges this build just computed, before anything downstream can
    # overwrite them. `live_gamelines` is recomputed from scratch every build:
    # measured 2026-08-16 on ONE slate, `rows_live_gameline_edged` read
    # 25 -> 4 -> 1 across three consecutive builds. CLV needs (edge at time T)
    # paired with (price at settlement) and the first half was never written
    # down, so by the time a game settled the row carrying its edge was long
    # gone. This records the OPEN half and computes no CLV.
    #
    # Deduplicated against the last record per market, so the file is a movement
    # history rather than a copy of the board per build, and it NEVER raises --
    # the board is the product, this is instrumentation for a measurement that
    # does not exist yet.
    from syndicate.features.shared.live_gameline_ledger import record_live_gamelines

    live_gameline_ledger = record_live_gamelines(grid, sport=sport, date_str=date_str)
    # PRINTED, not only carried in the payload: the payload is overwritten by
    # the next build, so these two counter sets were unreadable after the fact
    # -- which is what hid the 2026-09-12 loss of full-game rows (see
    # `live_gameline_build_line`). `print(flush=True)`, because `logger.info`
    # never reaches Render's log collector.
    print(
        live_gameline_build_line(
            sport, date_str, grid, live_gameline_coverage, live_gameline_ledger
        ),
        flush=True,
    )

    # SCORE THE LEDGER HERE, because here is the only place the sample and the
    # outcomes are both in hand. Measured 2026-08-17 01:0xZ: the ledger matches
    # zero `HOT_ARTIFACT_PATTERNS`, so nothing off-worker can read it, and a
    # FINISHED game retains no model probability on any served surface -- there
    # is no retrospective path. Riding this already-published artifact avoids a
    # new publish pattern and an edit to `artifact_publisher.py`, which an OPEN
    # lane holds.
    #
    # NEVER RAISES, same rule as the recorder above: the board is the product
    # and this is instrumentation. A failure is reported in the payload rather
    # than logged only, so a silent zero cannot be mistaken for "model scored
    # nothing".
    live_gameline_score = score_block_for_grid(grid, sport=sport, date_str=date_str)

    # RETAIN the score, here, for the same reason it is COMPUTED here: this is
    # the only place the sample and the outcomes are both in hand, and nothing
    # downstream keeps it. The served payload is overwritten by the next build,
    # and the board rolls to the next slate date at midnight Central.
    #
    # This REPLACES a laptop cron (`live-gameline-accuracy-snapshot`, 23:25 CT)
    # that lost 7 of its first 8 nights -- six to sitting disabled, and one to
    # Windows Modern Standby suspending its python child for 9h13m while the
    # scheduler and the model both ran normally (measured 2026-08-28; full chain
    # in `live_gameline_accuracy`'s docstring). Recording on every build also
    # removes the wall-clock DEADLINE that made a single missed run fatal.
    #
    # Appends only when `games_with_outcome` IMPROVES, so the build rate does
    # not multiply the file. Never raises, same rule as the recorder and scorer
    # above.
    #
    # ONE clock read, shared with the payload below, so the retained row's
    # `board_generated_at` is the SAME instant the artifact publishes rather
    # than a second reading microseconds later -- that field is how a retained
    # row is joined back to the build that produced it.
    generated_at = datetime.now(timezone.utc).isoformat()

    from syndicate.features.shared.live_gameline_accuracy import record_live_gameline_score

    live_gameline_accuracy = record_live_gameline_score(
        live_gameline_score,
        sport=sport,
        date_str=date_str,
        board_generated_at=generated_at,
    )

    margin_coverage = attach_margin_model(grid)

    # Market taxonomy, served rather than re-derived on the client -- the serve
    # path computes this and the artifact path did not, so the board's kind
    # selector fell back to an empty map and BOTH tabs claimed all 14 markets.
    # Computed here, pre-bound, for the same reason as everything else above.
    market_kinds: dict[str, str] = {}
    for row in grid:
        market_name = str(row.get("market") or "")
        row_kind = str(row.get("kind") or "")
        if market_name and row_kind:
            market_kinds.setdefault(market_name, row_kind)

    # BET SLIP (lane `bet-slip`, display-only, SYNDICATE_BET_SLIP absent = off): the DraftKings / Fanatics picks of
    # this build, logged and graded at the price shown. Pre-bound, on the rows this build already holds; never raises.
    from syndicate.features.shared.bet_slip import bet_slip_build_line, record_round

    bet_slip_result = record_round(grid, sport=sport, date_str=date_str)
    if bet_slip_result.get("enabled"):
        print(bet_slip_build_line(bet_slip_result), flush=True)

    # MOST LIKELY (display only, `SYNDICATE_MOST_LIKELY=off` stops it): the small candidate file the /most-likely page reads. Never raises.
    try:
        from syndicate.features.shared.most_likely import record_candidates

        record_candidates(grid, sport=sport, date_str=date_str)
    except Exception as exc:  # an import or write error here must never break a board build
        print(f"[most_likely] RECORD_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)

    # Summary BEFORE the bound: coverage must describe the real surface, not the
    # slice that happened to fit.
    summary = book_grid_summary(grid)
    total = len(grid)
    # IN-PLAY ROWS ARE TAKEN BEFORE THE ROW CAP (lane `live-inplay-board-cadence`).
    # Soccer's grid ran 11,677 rows against the 6,000 cap on 2026-09-19, so a
    # live match could be cut from the artifact while it was the one thing a
    # live bettor needed. Held aside for `write_book_grid_artifact`, never
    # added to the payload, so the grid file itself is unchanged.
    _remember_inplay_rows(sport, date_str, generated_at, grid)
    kind_reserve = book_grid_kind_reserve()
    bounded = bound_grid_rows(grid, max_rows, kind_reserve=kind_reserve)

    return {
        "version": BOOK_GRID_ARTIFACT_VERSION,
        "sport": str(sport or "").strip().lower(),
        "date": str(date_str or "").strip(),
        "generated_at": generated_at,
        "source_shard_bytes": shard_bytes,
        # RAW rows in the shard, unchanged in meaning by the `#331` reduction --
        # this field is how a partial shard is spotted, so it must keep counting
        # what the shard holds rather than what the pivot kept. `source_rows_kept`
        # is the reduced figure; the two together say how compressible the day was.
        "source_quote_rows": raw_quote_rows,
        "source_rows_kept": len(rows),
        "rows_total": total,
        "rows_truncated": max(0, total - len(bounded)),
        # Present ONLY when an override is active, so the default payload stays
        # byte-identical; with one active, the bound that produced
        # `rows_truncated` is readable off the served artifact.
        **({"row_cap": {"max_rows": int(max_rows), "kind_reserve": int(kind_reserve)}}
           if (int(max_rows) != BOOK_GRID_ARTIFACT_MAX_ROWS or kind_reserve) else {}),
        "summary": summary,
        # The three coverage payloads, persisted rather than recomputed. Each one
        # is how a blank column becomes attributable -- `no_chips_for_date` and
        # "the alias join failed" render identically without them, which is the
        # degraded-looks-legitimate trap `attach_game_state` documents at length.
        "game_state": game_state_coverage,
        "live_game_state": lens_state_coverage,
        "projections": projection_coverage,
        "live_projections": live_projection_coverage,
        # Separate key from `live_projections` on purpose: they are different
        # joins with different inputs and different failure modes, and folding
        # them together would make one family's zero look like the other's.
        "live_gamelines": live_gameline_coverage,
        # Counters only -- the records themselves are JSONL on the worker's disk.
        "live_gameline_ledger": live_gameline_ledger,
        # The SCORE of those records against realised outcomes. This is the only
        # way the sample leaves the worker: model vs market Brier on identical
        # rows, so "is the model worth anything" is answerable off a served API.
        "live_gameline_score": live_gameline_score,
        # Counters for the RETENTION of the score above -- `written`,
        # `skipped_not_improved`, `previous_best`. Served because the retained
        # file lives on the worker's disk: without these, "the history stopped
        # growing" and "every build saw no new final" are indistinguishable
        # from any surface reachable off-worker, which is precisely the blind
        # spot that let the old collector lose seven nights unnoticed.
        "live_gameline_accuracy": live_gameline_accuracy,
        "margin_model": margin_coverage,
        # Events dropped because their kickoff moved to another date's shard.
        # Served so a game missing from this date's grid is attributable.
        "moved_kickoff": moved_kickoff,
        "market_kinds": market_kinds,
        "rows": bounded,
    }


def _write_json_once(path: Path, payload: Any) -> None:
    """The same bytes `json.dump(payload, handle, ensure_ascii=False, default=str)` writes, in ONE write.

    `json.dump` streams through the pure-Python encoder in small chunks: for the 29.9 MB NBA grid that is about
    3,600 8 KB writes, each a GIL hand-off to the board loop on refresh-worker. `json.dumps` uses the C encoder
    and produces the identical text (todo #790; measured 2026-11-13 on the NBA grid: byte-identical, 1.0-4.8 s
    vs 4.8-5.8 s alone and 1.2 / 3.0 s vs 11.3 / 16.0 s beside a busy thread). The cost is one copy of the text
    in memory while it is written.
    """
    text = json.dumps(payload, ensure_ascii=False, default=str)
    with path.open("w", encoding="utf-8") as handle:
        handle.write(text)


def write_book_grid_artifact(sport: str, date_str: str, payload: dict[str, Any]) -> Path:
    path = book_grid_artifact_path(sport, date_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    _write_json_once(tmp, payload)
    os.replace(tmp, path)
    # Best effort and AFTER the grid is on disk: an overlay failure must never
    # cost the grid, which is what every other reader depends on.
    _write_inplay_overlay_best_effort(sport, date_str, payload)
    return path


def read_book_grid_artifact(sport: str, date_str: str) -> dict[str, Any] | None:
    """Read the precomputed grid. WEB-SIDE. Cheap: one file, already bounded.

    Returns None when absent, which the caller must render as a degraded board
    rather than as an empty grid -- see the module docstring.
    """
    path = book_grid_artifact_path(sport, date_str)
    try:
        if not path.is_file():
            return None
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


# ---------------------------------------------------------------------------
# IN-PLAY OVERLAY (lane `live-inplay-board-cadence`, user 2026-09-19: "we need
# live interval odds for all sports to reach the board faster"; "Build it,
# deploy ASAP").
#
# WHY. The served board's in-play rows come from the Layer 2 shortlist, which
# refresh-worker rewrites about every ~12 min (and a restart discards a build).
# Measured 2026-09-19: 15-25 min from a price move to the page, while this grid
# rebuilt every ~2-3 min with NCAAF in-play prices a median 119 s old. The
# overlay carries ONLY in-play rows whose price is fresh, turned into board
# cards by the SAME chain the shortlist uses (`build_layer2_rows` ->
# `select_shortlist` -> `layer2_rows_to_board_cards`), so line, side, best-book
# re-pick and no-vig fair are the board's own and not a second contract. Web
# merges it at serve time (`intelligence_state._layer2_fallback_recommendations`).
#
# PRICES ONLY. Every in-play row carried `model_edge_pct` None on 2026-09-19 and
# in-play market-fair staking is refused by default, so these cards change what
# a bettor SEES, not what the portfolio stakes: `portfolio_commit` reads
# `read_layer2_shortlist` directly and never this file.
#
# Kill switch: `SYNDICATE_INPLAY_OVERLAY=off` on either service (worker stops
# writing; web stops merging).
# ---------------------------------------------------------------------------

INPLAY_OVERLAY_VERSION = 1
INPLAY_OVERLAY_SPORTS: tuple[str, ...] = ("mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "soccer")
_INPLAY_OFF_VALUES = frozenset({"off", "0", "false", "no", "disabled"})
# (sport, date) -> (generated_at, rows): the latest build's in-play rows, held
# between `build_book_grid_artifact` and `write_book_grid_artifact`. One entry
# per sport/date, replaced on every build, so it cannot grow.
_INPLAY_ROWS: dict[tuple[str, str], tuple[Any, list[Mapping[str, Any]]]] = {}
# Sport/dates whose last published overlay had cards: an empty overlay is
# published only to CLEAR one of these, so a finished game leaves the board.
_INPLAY_PUBLISHED_NONEMPTY: set[tuple[str, str]] = set()
_INPLAY_READ_CACHE: dict[str, tuple[tuple[int, int], dict[str, Any]]] = {}


def inplay_overlay_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_INPLAY_OVERLAY") or "").strip().lower()
    return raw not in _INPLAY_OFF_VALUES


def _env_seconds(name: str, default: int) -> int:
    raw = str(os.environ.get(name) or "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        return default
    return value if value > 0 else default


def inplay_overlay_max_price_age_seconds() -> int:
    """A row older than this at grid build is NOT in-play-fresh (default 300 s)."""
    return _env_seconds("SYNDICATE_INPLAY_OVERLAY_MAX_PRICE_AGE_SECONDS", 300)


def inplay_overlay_max_file_age_seconds() -> int:
    """Web ignores an overlay written longer ago than this (default 360 s): a
    dead tick must degrade to the shortlist, not freeze stale prices as live."""
    return _env_seconds("SYNDICATE_INPLAY_OVERLAY_MAX_FILE_AGE_SECONDS", 360)


def inplay_overlay_cache_expiry_enabled() -> bool:
    """Web's combined-board cache is refused when a newer overlay landed.
    `SYNDICATE_INPLAY_OVERLAY_CACHE_EXPIRY=off` keeps the plain TTL."""
    raw = str(os.environ.get("SYNDICATE_INPLAY_OVERLAY_CACHE_EXPIRY") or "").strip().lower()
    return inplay_overlay_enabled() and raw not in _INPLAY_OFF_VALUES


def inplay_overlay_cache_min_age_seconds() -> int:
    """A cached board younger than this is served even if an overlay landed
    (default 45 s): one rebuild per 45 s per web worker at most."""
    return _env_seconds("SYNDICATE_INPLAY_OVERLAY_CACHE_MIN_AGE_SECONDS", 45)


def newest_inplay_overlay_mtime(dates: Iterable[str]) -> float:
    """WEB-SIDE. The newest overlay file's mtime across every sport and date,
    0.0 when there is none. One stat per (sport, date); nothing is read."""
    newest = 0.0
    for date_str in dates:
        for sport in INPLAY_OVERLAY_SPORTS:
            try:
                mtime = book_grid_inplay_artifact_path(sport, str(date_str)).stat().st_mtime
            except OSError:
                continue
            if mtime > newest:
                newest = mtime
    return newest


def book_grid_inplay_artifact_path(sport: str, date_str: str) -> Path:
    """Beside the grid, so the existing `book_grid_*.json` publish pattern and
    the 7-day `book_grid` retention rule cover it with no allowlist edit
    (`artifact_retention._artifact_date` reads its date the same way)."""
    return book_grid_artifact_path(sport, date_str).with_name(f"book_grid_inplay_{str(date_str).strip()}.json")


def _row_age_seconds(row: Mapping[str, Any]) -> float | None:
    for key in ("seen_age_seconds", "age_seconds"):
        value = row.get(key)
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            continue
        if parsed == parsed and parsed >= 0:
            return parsed
    return None


def is_inplay_fresh_row(row: Any, *, max_age_seconds: float) -> bool:
    """A live game's row whose price was seen within `max_age_seconds` of the build."""
    if not isinstance(row, Mapping):
        return False
    game = row.get("game")
    if not isinstance(game, Mapping) or str(game.get("state") or "").strip().lower() != "live":
        return False
    age = _row_age_seconds(row)
    return age is not None and age <= max_age_seconds


def select_inplay_rows(grid: Any, *, max_age_seconds: float | None = None) -> list[Mapping[str, Any]]:
    limit = float(max_age_seconds if max_age_seconds is not None else inplay_overlay_max_price_age_seconds())
    return [row for row in (grid or []) if is_inplay_fresh_row(row, max_age_seconds=limit)]


def _remember_inplay_rows(sport: Any, date_str: Any, generated_at: Any, grid: Any) -> None:
    """Called by the builder BEFORE its row cap. Never raises."""
    try:
        if not inplay_overlay_enabled():
            return
        key = (str(sport or "").strip().lower(), str(date_str or "").strip())
        _INPLAY_ROWS[key] = (generated_at, select_inplay_rows(grid))
    except Exception:
        pass


# ONE CONTEXT PER OVERLAY BUILD (lane book-grid-overlay-starvation, todo #790; user 2026-11-13 "Yes, fix
# #790 here").
#
# The overlay used to call the card builder with no row context. A prop card's recent-form evidence
# (`layer2_row_context.row_recent_matchup_text`) then fell back to a module state keyed on the WALL-CLOCK
# MINUTE: its read cache (every box-score file parsed) and its 60 s per-sport budget both started over
# each minute. A build spanning four minutes re-parsed the files four times and got four 60 s budgets. On
# 11-11 the NBA overlay took 94-234 s a build with NBA live (median 136 s), and refresh-worker's book-grid
# tick, which prices every sport's live lines one sport after another, ran back to back (median gap
# 65 -> 307 s). The NCAAB overlay went 292 s between builds and web dropped it as stale (`stale_371s`).
#
# Now each build passes one context: one read cache, one budget for the whole build, and the board's
# date (so the sentence memo the shortlist build fills is shared). The budget is the overlay's own,
# smaller than the shortlist's 60 s: an in-play card re-prices first, and its "Recent form" sentence is
# context. A card past the budget shows no sentence that build. The sentence memo (30 min, keyed on the
# line) carries every card whose line did not move.
#   SYNDICATE_INPLAY_OVERLAY_EVIDENCE_SECONDS  per-sport evidence budget per build (default 20)
#   SYNDICATE_INPLAY_OVERLAY_BUILD_CONTEXT=off the bare call, as before
_INPLAY_EVIDENCE_SECONDS_DEFAULT = 20


def inplay_overlay_build_context_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_INPLAY_OVERLAY_BUILD_CONTEXT") or "").strip().lower()
    return raw not in _INPLAY_OFF_VALUES


def inplay_overlay_evidence_seconds() -> int:
    return _env_seconds("SYNDICATE_INPLAY_OVERLAY_EVIDENCE_SECONDS", _INPLAY_EVIDENCE_SECONDS_DEFAULT)


def inplay_overlay_row_context(date_str: str) -> dict[str, Any] | None:
    """The card builder's context for ONE overlay build, or None when switched off (the bare call)."""
    if not inplay_overlay_build_context_enabled():
        return None
    return {
        "selected_date": str(date_str or "").strip(),
        "recent_matchup": {"read_cache": {}, "spent": {}, "logged": set()},
        "recent_matchup_budget_seconds": float(inplay_overlay_evidence_seconds()),
    }


def _accepts_row_context(card_builder: Any) -> bool:
    """Whether the card builder takes `row_context` (`layer2_shortlist`'s guard for `openings`, same reason)."""
    import inspect

    try:
        return "row_context" in inspect.signature(card_builder).parameters
    except (TypeError, ValueError):
        return False


def build_inplay_overlay(
    sport: str, date_str: str, rows: list[Mapping[str, Any]], *, grid_generated_at: Any = None
) -> dict[str, Any]:
    """The overlay payload: board cards for these in-play rows, built by the
    shortlist's own chain. Raises on a card-builder failure; the writer catches.

    The build runs inside a per-build lookup scope (todo #790, lane
    nba-overlay-card-cost): the card builder's per-card file checks -- the data
    root, the NBA odds root, the calibration profile's, the closing-line files'
    and the team-results sources' stat -- are answered once per build. It runs
    on refresh-worker's main thread beside the busy board loop, and each check
    was a GIL hand-off: measured offline 2026-11-16, a warm 2,000-card NBA build
    made ~50,000 of them and took 139.9 s beside one busy thread (3.6 s alone);
    once per build, 6.1 s, the same cards. `timings` says which branch ran:
    `lookups_resolved` / `lookups_reused` inside the scope, `lookup_scope=off`
    when SYNDICATE_BUILD_LOOKUP_SCOPE is off.
    """
    from syndicate.features.shared.build_lookup_scope import lookup_scope, scope_counts

    with lookup_scope():
        before = scope_counts()
        overlay = _build_inplay_overlay(sport, date_str, rows, grid_generated_at=grid_generated_at)
        after = scope_counts()
    timings = overlay.setdefault("timings", {})
    if before is None or after is None:
        timings["lookup_scope"] = "off"
    else:
        timings["lookups_resolved"] = after[0] - before[0]
        timings["lookups_reused"] = after[1] - before[1]
    return overlay


def _build_inplay_overlay(
    sport: str, date_str: str, rows: list[Mapping[str, Any]], *, grid_generated_at: Any = None
) -> dict[str, Any]:
    import time as _time

    from syndicate.features.shared.layer2_board import (
        build_layer2_rows,
        layer2_rows_to_board_cards,
        select_shortlist,
    )

    slug = str(sport or "").strip().lower()
    cards: list[dict[str, Any]] = []
    opportunities: list[dict[str, Any]] = []
    refused: dict[str, int] = {}
    # Where a build's time goes, for the INPLAY_OVERLAY line: candidates, shortlist, cards, and the
    # recent-form evidence inside the cards (#790).
    timings: dict[str, Any] = {}
    context = inplay_overlay_row_context(date_str)
    if rows:
        started = _time.perf_counter()
        result = build_layer2_rows(rows)
        timings["rows_ms"] = round((_time.perf_counter() - started) * 1000)
        opportunities = [dict(item) for item in (result.get("opportunities") or []) if isinstance(item, Mapping)]
        for item in opportunities:
            if not str(item.get("sport") or "").strip():
                item["sport"] = slug
        started = _time.perf_counter()
        shortlist = (select_shortlist(opportunities) or {}) if opportunities else {}
        chosen = shortlist.get("rows") or []
        timings["shortlist_ms"] = round((_time.perf_counter() - started) * 1000)
        refused = inplay_overlay_shortlist_refusals(shortlist)
        started = _time.perf_counter()
        if context is not None and _accepts_row_context(layer2_rows_to_board_cards):
            built = layer2_rows_to_board_cards(chosen, row_context=context)
        else:
            context = None  # the bare call: nothing to report as this build's evidence
            built = layer2_rows_to_board_cards(chosen)
        timings["cards_ms"] = round((_time.perf_counter() - started) * 1000)
        for card in built:
            if not isinstance(card, Mapping):
                continue
            tagged = dict(card)
            tagged["source"] = "layer2_inplay_overlay"
            tagged["inplay_overlay"] = True
            tagged["price_grid_generated_at"] = grid_generated_at
            cards.append(tagged)
    if context is not None:
        spent = (context.get("recent_matchup") or {}).get("spent") or {}
        timings["evidence_s"] = round(float(sum(spent.values())), 1)
        timings["evidence_budget_s"] = context.get("recent_matchup_budget_seconds")
    else:
        timings["evidence_s"] = None
    return {
        "version": INPLAY_OVERLAY_VERSION,
        "sport": slug,
        "date": str(date_str or "").strip(),
        "grid_generated_at": grid_generated_at,
        "written_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "max_price_age_seconds": inplay_overlay_max_price_age_seconds(),
        "rows_inplay": len(rows or []),
        "opportunities": len(opportunities),
        "cards": cards,
        # Why `select_shortlist` dropped opportunities (lane wncaab-overlay-zero-cards).
        "shortlist_refused": refused,
        "timings": timings,
    }


#: `select_shortlist` keys that start with `rows_` but are budgets, sizes or admissions, not refusals.
_SHORTLIST_NON_REFUSAL_KEYS = frozenset({
    "rows_total_budget", "rows_per_game", "rows_bytes", "rows_pct_of_keyvalue_max",
    "rows_admitted_by_blend", "rows_admitted_by_movement", "rows_allocated_by_sport",
})


def inplay_overlay_shortlist_refusals(shortlist: Mapping[str, Any] | None) -> dict[str, int]:
    """`select_shortlist`'s positive `rows_*` refusal counts, for the INPLAY_OVERLAY line.

    The overlay used to keep only the chosen rows, so a build with opportunities and 0 cards logged
    no reason. Measured 2026-11-16 (lane wncaab-overlay-zero-cards): every WNCAAB in-play build
    21:04-21:58Z published 0 cards from 6-22 opportunities. A read-only replay found the cause:
    `rows_below_value_floor` refused all of them (market EV -6..-10% against the -2% floor; the
    live join had withheld the model price for quote age). Per-sport, sample and by-reason
    breakdowns are dicts and are skipped: the overlay is one sport, so the totals say it.
    """
    out: dict[str, int] = {}
    for key, value in (shortlist or {}).items():
        name = str(key)
        if not name.startswith("rows_") or name in _SHORTLIST_NON_REFUSAL_KEYS:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            continue
        out[name] = int(value)
    return dict(sorted(out.items()))


def write_book_grid_inplay_overlay(sport: str, date_str: str, overlay: Mapping[str, Any]) -> Path:
    path = book_grid_inplay_artifact_path(sport, date_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    _write_json_once(tmp, overlay)
    os.replace(tmp, path)
    return path


def _publish_inplay_overlay(path: Path) -> bool:
    try:
        from syndicate.features.shared.artifact_publisher import publish_hot_artifact

        return bool(publish_hot_artifact(path, timeout_seconds=30))
    except Exception:
        return False


def _write_inplay_overlay_best_effort(sport: str, date_str: str, payload: Mapping[str, Any]) -> None:
    """Build, write and publish this sport/date's overlay. NEVER raises.

    Rows come from the builder's pre-cap stash when it matches this payload's
    build, else from the (capped) payload rows. An overlay with no cards is
    written and published only when the previous one had cards, so a game that
    ends leaves the board instead of lingering until the file ages out.
    """
    import time as _time

    started = _time.monotonic()
    key = (str(sport or "").strip().lower(), str(date_str or "").strip())
    try:
        if not inplay_overlay_enabled():
            return
        stashed = _INPLAY_ROWS.pop(key, None)
        generated_at = payload.get("generated_at") if isinstance(payload, Mapping) else None
        if stashed is not None and stashed[0] == generated_at:
            rows = stashed[1]
        else:
            rows = select_inplay_rows((payload or {}).get("rows") if isinstance(payload, Mapping) else [])
        if not rows and key not in _INPLAY_PUBLISHED_NONEMPTY:
            return
        overlay = build_inplay_overlay(key[0], key[1], rows, grid_generated_at=generated_at)
        path = write_book_grid_inplay_overlay(key[0], key[1], overlay)
        published = _publish_inplay_overlay(path)
        if overlay["cards"]:
            _INPLAY_PUBLISHED_NONEMPTY.add(key)
        else:
            _INPLAY_PUBLISHED_NONEMPTY.discard(key)
        print(
            f"[book_grid] INPLAY_OVERLAY sport={key[0]} date={key[1]} rows_inplay={overlay['rows_inplay']} "
            f"opportunities={overlay['opportunities']} cards={len(overlay['cards'])} published={published} "
            f"elapsed_ms={(_time.monotonic() - started) * 1000:.0f} "
            # The phases (#790): candidates, shortlist, cards, and the cards' recent-form evidence.
            + " ".join(f"{name}={value}" for name, value in (overlay.get("timings") or {}).items())
            # Why the shortlist dropped opportunities: one space-free token, LAST, so the key=value
            # readers and the adjacent lookups_* pair are untouched (lane wncaab-overlay-zero-cards).
            + " refused=" + json.dumps(overlay.get("shortlist_refused") or {}, separators=(",", ":"), sort_keys=True),
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 -- an overlay must never cost the grid
        print(f"[book_grid] INPLAY_OVERLAY_FAILED sport={key[0]} date={key[1]} {type(exc).__name__}: {exc}", flush=True)


def read_book_grid_inplay_overlay(sport: str, date_str: str) -> dict[str, Any] | None:
    """WEB-SIDE. The overlay for one sport/date, cached per process by the file's
    (mtime, size), so a board rebuild costs one stat per sport when nothing moved."""
    path = book_grid_inplay_artifact_path(sport, date_str)
    try:
        stat = path.stat()
    except OSError:
        return None
    signature = (int(stat.st_mtime_ns), int(stat.st_size))
    cached = _INPLAY_READ_CACHE.get(str(path))
    if cached is not None and cached[0] == signature:
        return cached[1]
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    _INPLAY_READ_CACHE[str(path)] = (signature, payload)
    return payload


def inplay_overlay_cards(date_str: str, *, now: datetime | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """WEB-SIDE. Every fresh overlay card for this date, plus what was skipped and why.

    An overlay whose `written_at` is older than `inplay_overlay_max_file_age_seconds()`
    is skipped: the tick that feeds it died or the worker restarted, and the board
    must fall back to the shortlist rather than present stale prices as live.
    """
    report: dict[str, Any] = {"sports": {}, "newest_written_at": None}
    if not inplay_overlay_enabled():
        report["disabled"] = True
        return [], report
    moment = now or datetime.now(timezone.utc)
    limit = inplay_overlay_max_file_age_seconds()
    cards: list[dict[str, Any]] = []
    for sport in INPLAY_OVERLAY_SPORTS:
        overlay = read_book_grid_inplay_overlay(sport, date_str)
        if not overlay:
            continue
        written = str(overlay.get("written_at") or "")
        try:
            written_dt = datetime.fromisoformat(written.replace("Z", "+00:00"))
        except ValueError:
            report["sports"][sport] = "unreadable_written_at"
            continue
        age = (moment - written_dt).total_seconds()
        if age > limit:
            report["sports"][sport] = f"stale_{int(age)}s"
            continue
        sport_cards = [dict(card) for card in (overlay.get("cards") or []) if isinstance(card, Mapping)]
        report["sports"][sport] = len(sport_cards)
        cards.extend(sport_cards)
        if report["newest_written_at"] is None or written > report["newest_written_at"]:
            report["newest_written_at"] = written
    return cards, report


def inplay_overlay_identity(card: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    """What an overlay card REPLACES: the same game, market, segment and player.
    Deliberately NOT the line or side, so a moved line replaces the old one."""

    def norm(value: Any) -> str:
        return str(value or "").strip().lower()

    return (
        norm(card.get("sport") or card.get("sport_slug")),
        norm(card.get("event_id") or card.get("game_pk")),
        norm(card.get("market") or card.get("market_key")),
        norm(card.get("segment")) or "full",
        norm(card.get("player_name")),
    )
