"""Build the Layer 2 shortlist from the Layer 1 grid, worker-side.

WHY THIS IS A SEPARATE MODULE. `layer2_board.py` turns a grid into ranked
candidates but does not know where grids come from; `_build_candidate_pool`
knows the slate but should not grow another 60 lines of market plumbing. This is
the join, and keeping it out of `intelligence_state.py` means the OOM-sensitive
function gains one call, not a new subsystem.

ARTIFACT-BASED, NOT REQUEST-BASED. Its output goes into the candidate-pool
payload, which is persisted and read by web via `read_intelligence_board_state`.
Web computes nothing. Beyond CLAUDE.md's rule, there is a Layer-2-specific
reason: a board recomputed per request cannot be settled -- there is no record
of what was recommended at what price, so `settled: 0` would stay 0 structurally.

SCOPED TO SPORTS THAT ARE ACTUALLY ON. All eight sports are never active at
once -- 4 today, 7 at the October peak, 6 in December -- and only sports with a
manifest in this build have a shard worth reading. The caller passes the sports
it already resolved, so this never widens the read set.

MEMORY, already measured (postmortem §1.1d, docs/ai_context/): the cost of a
shard is its FIRST read -- ~6.3x file size, never returned to the OS -- and
repeated reads are free. `_collect_candidates` has already read these same
shards earlier in the same build (via `enrich_prop_rows` -> `quote_ref_for_bet`
-> `read_book_quotes`), so this adds grid/candidate structures on top of an
already-paid read, not a new one. That is why this is safe to run here and would
not have been safe as a separate sweep over sports nobody had read.
"""

from __future__ import annotations

import functools
import json
import os
import threading
import time
from typing import Any, Iterable, Mapping


_UNSET = object()


def _date_start_central(selected_date: Any):
    """Midnight Central at the start of `selected_date` (an aware datetime), or None if it is not a date."""
    from datetime import date, datetime, time
    from zoneinfo import ZoneInfo

    try:
        day = date.fromisoformat(str(selected_date or "").strip()[:10])
    except ValueError:
        return None
    return datetime.combine(day, time.min, tzinfo=ZoneInfo("America/Chicago"))


def _quote_age_percentiles(values: list[float]) -> tuple[float, float, float] | None:
    """(p50, p90, max) over a sorted copy, or None when there is nothing to report."""
    if not values:
        return None
    ordered = sorted(values)
    def _at(fraction: float) -> float:
        # Nearest-rank. No interpolation on purpose: these are observation ages
        # in seconds and an interpolated age is not an age anything actually had.
        index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
        return ordered[index]
    return (_at(0.5), _at(0.9), ordered[-1])


# `_KEY_FIELDS` positions in `odds_book_quotes._quote_key`'s "|"-joined string.
# The GROUP is every field that identifies the market; bookmaker, selection and
# line are what VARY within it. Mirrors `book_grid._line_group_key` plus the
# `kind` term, and is asserted against the real `_KEY_FIELDS` at call time so a
# reordering there cannot silently mis-slice this.
_QUOTE_KEY_ORDER = ("sport", "kind", "event_id", "bookmaker", "segment", "market", "selection", "player_name", "line")
_QUOTE_GROUP_FIELDS = ("sport", "kind", "event_id", "segment", "market", "player_name")


def _fold_group_term(field: str, value: Any) -> str:
    """A group term, folded the same way `book_grid._instance_key` folds it.

    **BOTH SIDES OF THIS COMPARISON MUST FOLD, AND THE FAILURE MODE IS A DROP.**

    `_classify_stale_row` matches a GRID row's fields against groups sliced out
    of `last_seen` keys, and those two now come from different vocabularies:
    `book_grid` folds the player name into one instance and labels the row with
    ONE of the raw spellings, while `last_seen` is keyed off
    `odds_book_quotes._KEY_FIELDS`, which is the append-only change log and
    still carries every spelling separately. Unfolded, a merged row would find
    only the stamps written under the spelling it happens to display.

    That is not a cosmetic miss. An empty group returns `market_gone`, and
    `market_gone` is the ONE label that DROPS the row -- so a failed join here
    deletes a live market rather than degrading a diagnostic. Folding both sides
    keeps the lookup total.

    `_KEY_FIELDS` itself is deliberately NOT normalised: it is the dedup key an
    append-only log is written against, `quote_rows_from_kalshi_matches`
    documents what a key collision does there, and `_classify_stale_row` guards
    on its exact field ORDER. The repair belongs at the comparison, not in the
    log.
    """
    from syndicate.features.shared.odds_book_quotes import fold_market_identity_term

    return fold_market_identity_term(field, value)

# NO ABSOLUTE STALENESS THRESHOLD LIVES HERE, and the first two attempts both
# had one. `#569`.
#
# A flat 900s was wrong because sweep cadence is PER SPORT and fixture-aware
# (`#440` Phase 1b): measured 2026-08-26, nfl runs a 28800s interval when its
# next fixture is 26h out, ncaaf 86400s, wnba 7200s. Against a 900s bar every
# one of those reads "frozen" ALWAYS, which made the label a fact about config
# rather than about health -- and produced a false outage report on nfl.
#
# Comparing against the sport's own interval is the obvious repair and is ALSO
# wrong here: `_pregame_sweep_interval_for_tick` is fixture-aware, and the
# decision that produced this sidecar was made on LIVE-ODDS-WORKER with that
# service's fixture data. Recomputing it on refresh-worker can disagree --
# verified locally, where the same call returns 7200 for nfl against
# production's 28800, because the fixture lookup finds nothing here.
#
# So the comparison is to the SIDECAR'S OWN AGE, which needs no interval and no
# cross-service agreement: a row roughly as old as the newest stamp in the file
# was seen at the last sweep and is as fresh as that sport gets, however rarely
# it sweeps. A row MUCH older was skipped by sweeps that demonstrably happened,
# which is the real defect and the only case worth classifying.


def _index_last_seen(last_seen: Mapping[str, str]) -> dict[tuple[str, ...], dict[str, str]]:
    """`{group tuple -> {line -> freshest stamp}}`, built ONCE per sport.

    WHY THIS EXISTS: `_classify_stale_row` rescanned every `last_seen` entry for
    every row it classified. That was affordable only because the caller
    classified **3 rows per sport** -- and that cap is precisely what hid the
    finding this index exists to expose. Lifting the cap without an index would
    have been 288 x 22,544 = 6.5M string splits for soccer alone, on the
    memory-constrained worker.

    Indexed, classifying EVERY stale row is cheaper than today's three: one pass
    to build, then a dict hit per row.

    Malformed keys are skipped here exactly as the scan skipped them, so the
    index cannot resolve a group the scan would have refused.
    """
    index: dict[tuple[str, ...], dict[str, str]] = {}
    width = len(_QUOTE_KEY_ORDER)
    group_positions = [_QUOTE_KEY_ORDER.index(f) for f in _QUOTE_GROUP_FIELDS]
    for key, stamp in last_seen.items():
        parts = key.split("|")
        if len(parts) != width:
            continue
        group = tuple(
            _fold_group_term(_QUOTE_KEY_ORDER[i], parts[i]) for i in group_positions
        )
        line = parts[-1]
        bucket = index.setdefault(group, {})
        # FRESHEST per line, because the scan took the max and this must not
        # differ from it. Two books quoting the same line write two keys.
        if stamp > bucket.get(line, ""):
            bucket[line] = str(stamp)
    return index


def _index_own_looks(last_seen: Mapping[str, str]) -> dict[tuple[str, ...], str]:
    """`{(group..., line, bookmaker) -> freshest stamp}`: when THIS file last looked at a row's own quote. `#802`.

    **A ROW'S AGE AND THE REFERENCE IT IS JUDGED AGAINST MUST COME FROM THE SAME READ, and they did not.** A row's
    `quote_seen_age_seconds` is computed when the shortlist builds that sport's grid, early in the board build. The
    reference (`_sweep_reference_age`) is read from the state file at the drop step, minutes later. An odds pull that
    lands in between re-stamps the row's own key, so the reference says "a pass looked seconds ago" while the row still
    carries the age it had BEFORE that pass, and every single-line prop group reads as dead.

    Measured 2026-11-14 (lane `board-market-gone-snapshot-age`): NFL's pull was captured 12:38:02Z and written before
    the 12:38:20Z drop step (reference 17 s); `MARKET_GONE_DROPPED nfl=454` and the NFL board went 1,216 -> 883 rows.
    The next build, 12:42Z, read the SAME pass (reference 213 s) with no new pull and kept them (`nfl=6`). The NFL
    writer stamps one `captured_at` after fetching and writes every shard at once
    (`fetch_nfl_oddsapi_props_local.py`), so the pass was whole by the drop step. Same cause behind 11 of the 12 NFL
    board drops 11-12..11-13 (290-580 rows each, baseline ~50), the 11-12 3:30 PM cheat sheet among them.

    Keyed by the row's OWN book and line, not by "any book on the line": a different book still quoting the line says
    nothing about the price this row carries. Selection is left out because the board row's side and the log's
    `selection` are different vocabularies, and either side of the same book's line is a look at that book's market.
    Group terms are folded exactly as `_index_last_seen` folds them.
    """
    index: dict[tuple[str, ...], str] = {}
    width = len(_QUOTE_KEY_ORDER)
    group_positions = [_QUOTE_KEY_ORDER.index(f) for f in _QUOTE_GROUP_FIELDS]
    book_position = _QUOTE_KEY_ORDER.index("bookmaker")
    for key, stamp in last_seen.items():
        parts = key.split("|")
        if len(parts) != width or not stamp:
            continue
        own = tuple(_fold_group_term(_QUOTE_KEY_ORDER[i], parts[i]) for i in group_positions) + (
            parts[-1],
            parts[book_position].strip().lower(),
        )
        if str(stamp) > index.get(own, ""):
            index[own] = str(stamp)
    return index


def _row_own_look_age(row: Mapping[str, Any], own_index: Mapping[tuple[str, ...], str] | None, now: Any) -> float | None:
    """Seconds since the judging file last looked at this row's own book and line, or None when it never did. `#802`.

    The line is spelled as `odds_book_quotes._quote_key` spells it (`str(value or "")`), the book as the price's own
    `quote.bookmaker`. None (no book, no entry, unparseable stamp) changes nothing: the row keeps its grid age.
    """
    if not own_index:
        return None
    from datetime import datetime, timezone

    quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
    book = str((quote or {}).get("bookmaker") or row.get("bookmaker") or "").strip().lower()
    if not book:
        return None
    stamp = own_index.get(_row_quote_group(row) + (str(row.get("line") or ""), book))
    if not stamp:
        return None
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return max(0.0, (now - parsed).total_seconds())


def _classify_stale_row(
    row: Mapping[str, Any],
    last_seen: Mapping[str, str],
    now_iso: str,
    sidecar_newest_age: float | None = None,
    group_index: Mapping[tuple[str, ...], Mapping[str, str]] | None = None,
    row_seen_age: float | None = None,
) -> str:
    """`sidecar_frozen` / `orphaned_line` / `market_gone` for one stale row. `#569`.

    `row_seen_age`, when given, is the row's age measured from the SAME state-file read as `sidecar_newest_age`
    (`_row_own_look_age`, `#802`) and replaces the grid's `quote_seen_age_seconds` in both tests below.

    **`sidecar_frozen` IS THE FIRST QUESTION, and it was missing from the first
    version — which produced a WRONG ANSWER in production, not a near miss.**
    Measured 2026-08-26 19:15Z: wnba read `orphaned_line=2 of 3` while its
    sidecar was not being written AT ALL (`ODDS_SWEEP_OUTCOME wrote=False`).

    Why the old test had to fail there: when a sidecar stops being written every
    key freezes, but at STAGGERED moments — whichever instant each was last
    observed before writes stopped. A key frozen 10 minutes before the stop
    looks hours fresher than one frozen 4 hours before it, and a
    "fresher sibling exists" test reads that as supersession. **A staggered
    freeze and a live line move are indistinguishable from sibling stamps
    alone.** The only thing that separates them is whether the FILE is still
    advancing, which is a property of the sidecar and not of any row in it.

    So: if nothing in the whole sidecar is recent, the answer is "we stopped
    looking", and neither of the other two labels may be returned.

    THE DISCRIMINATOR, and it is the whole point of this function. A row whose
    `seen_age` grows at 1.0x wall clock got there one of two ways, and they have
    OPPOSITE fixes:

      orphaned_line  the market is LIVE and still being quoted, but this row's
                     (bookmaker, selection, line) triple was superseded. `line`
                     is in `_KEY_FIELDS`, so a book moving its line MINTS A NEW
                     KEY and the old one can never be observed again --
                     documented as intended at `odds_book_quotes.py:120`.
                     `drop_superseded_lines` is supposed to catch these and did
                     not.  ->  the GRID is serving a superseded line.

      market_gone    NOTHING in the group has been seen recently. The feed
                     stopped quoting this market entirely, so there is no
                     fresher sibling for `drop_superseded_lines` to compare
                     against and nothing drops it.  ->  the FEED stopped, and
                     only the 14-hour ceiling bounds it.

    Decided by asking the STATE FILE, not the grid: the grid has already had
    superseded lines dropped, so the orphan we are looking for may not be in it.
    The state file keeps every key ever observed, which is exactly why it can
    answer this and the grid cannot.
    """
    # FIRST, before anything reads a sibling stamp.
    if sidecar_newest_age is None:
        return "unknown_no_sidecar_age"

    row_quote = row.get("quote")
    row_seen = row_quote.get("quote_seen_age_seconds") if isinstance(row_quote, Mapping) else None
    if row_seen_age is not None:
        row_seen = row_seen_age
    if not isinstance(row_seen, (int, float)) or isinstance(row_seen, bool):
        return "unknown_no_row_age"
    if float(row_seen) <= sidecar_newest_age * 1.5 + 300.0:
        return "as_fresh_as_sweep"

    try:
        from syndicate.features.shared.odds_book_quotes import _KEY_FIELDS

        if tuple(_KEY_FIELDS) != _QUOTE_KEY_ORDER:
            return "unknown_key_order_changed"
    except Exception:
        return "unknown_no_key_fields"

    # FOLDED on this side too -- see `_fold_group_term`. The grid row carries a
    # display spelling and `last_seen` carries every raw one; comparing them
    # unfolded makes a merged row's group come back empty, which this function
    # reports as `market_gone` and the caller acts on by DROPPING the row.
    want = {f: _fold_group_term(f, row.get(f)) for f in _QUOTE_GROUP_FIELDS}
    idx = {f: _QUOTE_KEY_ORDER.index(f) for f in _QUOTE_GROUP_FIELDS}
    row_line = str(row.get("line") or "")

    freshest_other_line = ""
    if group_index is not None:
        # SAME ANSWER, ONE DICT HIT. The `!= row_line` filter is preserved: a
        # sibling on the SAME line is a different book or selection, which is
        # not the orphan test. Kept identical to the scan below so the index
        # cannot change a verdict, only the cost of reaching it.
        for line, stamp in (group_index.get(tuple(want[f] for f in _QUOTE_GROUP_FIELDS)) or {}).items():
            if line == row_line:
                continue
            if stamp > freshest_other_line:
                freshest_other_line = str(stamp)
    else:
        for key, stamp in last_seen.items():
            parts = key.split("|")
            if len(parts) != len(_QUOTE_KEY_ORDER):
                continue
            if any(
                _fold_group_term(f, parts[idx[f]]) != want[f] for f in _QUOTE_GROUP_FIELDS
            ):
                continue
            if parts[-1] == row_line:
                continue  # same line, different book/selection -- not the orphan test
            if stamp > freshest_other_line:
                freshest_other_line = str(stamp)

    if not freshest_other_line:
        return "market_gone"
    # A sibling line observed materially more recently than this row means the
    # market is live and this row is the orphan. 15 min mirrors
    # `_STALE_ALT_LINE_LAG_SECONDS`, so a "yes" here is a row that guard should
    # have dropped.
    try:
        from datetime import datetime, timezone

        def _dt(v: str):
            return datetime.fromisoformat(v.replace("Z", "+00:00")).replace(tzinfo=timezone.utc) if v else None

        now = _dt(now_iso)
        sib = _dt(freshest_other_line)
        if now is None or sib is None:
            return "unknown_unparsable_stamp"
        sib_age = (now - sib).total_seconds()
    except Exception:
        return "unknown_unparsable_stamp"

    # `row_seen` was read and type-checked above (and replaced by `row_seen_age` when the caller measured one).
    return "orphaned_line" if (float(row_seen) - sib_age) > 900 else "market_gone"


# The share of recently-seen keys a pass must have re-observed to count as "the
# sweep" a row is compared with. See `_sweep_reference_age`.
_MARKET_GONE_REFERENCE_COVERAGE = 0.5


def _sweep_reference_age(last_seen: Mapping[str, str], now: Any) -> tuple[float, float]:
    """`(newest_age, reference_age)` in seconds for one state file.

    **THE NEWEST STAMP IS NOT "THE SWEEP", and treating it as one deleted live
    markets.** Captures are PARTIAL: soccer is swept per league on different
    cadences, and MLB runs small prop passes between its full ones. Measured
    2026-09-16 (lane `soccer-board-tomorrow-shortlist-collapse`):
    `soccer_source/.../2026-09-19.state.json` had 67 events in 9 leagues last
    seen 14:11-14:12Z and 4 La Liga events at 15:09Z. Against the 15:09 stamp,
    every other league's row read as older than the sweep, found no fresher
    sibling, and was dropped as `market_gone` -- served soccer went 1,089 -> 186,
    flapping build to build (`MARKET_GONE_DROPPED soccer=` 9 / 828 / 883 / 20).
    MLB flapped the same way (1,098 / 5) whenever a partial prop pass followed a
    full one.

    The reference is instead the most recent pass that re-observed at least
    `_MARKET_GONE_REFERENCE_COVERAGE` of the keys seen within the board's own
    quote-age ceiling. Replayed with the real classifier on those files: soccer
    false `market_gone` 2,971 -> 0 with rows last seen 90+ min before the pass
    still dropped (79 of 106); MLB with a partial pass 20 min after the full
    one, 14,113 -> 0, 554 older rows still dropped.

    When no key falls inside the ceiling the reference IS the newest stamp,
    which is exactly the old behaviour -- a sidecar that has not advanced at all
    still protects its rows (the slow-sweep case).

    Raises ValueError when no stamp parses; the caller keeps the rows.
    """
    import math
    from datetime import datetime, timezone

    try:
        from syndicate.features.shared.layer2_board import SHORTLIST_MAX_QUOTE_AGE_SECONDS as window
    except Exception:  # noqa: BLE001
        window = 14 * 3600
    ages: list[float] = []
    for stamp in last_seen.values():
        try:
            parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        except Exception:  # noqa: BLE001
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        ages.append(max(0.0, (now - parsed).total_seconds()))
    if not ages:
        raise ValueError("no parseable last-seen stamp")
    ages.sort()
    newest_age = ages[0]
    recent = [age for age in ages if age <= float(window)]
    if not recent:
        return newest_age, newest_age
    need = max(1, math.ceil(len(recent) * _MARKET_GONE_REFERENCE_COVERAGE))
    return newest_age, recent[need - 1]


_ROW_DATE_HORIZON_DAYS = 3


def _row_kickoff_dates(grid: Iterable[Any], selected_date: str) -> list[str]:
    """Distinct CENTRAL kickoff dates of `grid`'s rows within [selected, selected + horizon]."""
    from datetime import date, timedelta

    from syndicate.features.shared.timezone import central_date_from_iso

    try:
        start = date.fromisoformat(str(selected_date or "")[:10])
    except ValueError:
        return []
    end = start + timedelta(days=_ROW_DATE_HORIZON_DAYS)
    found: set[str] = set()
    for row in grid or []:
        if not isinstance(row, Mapping):
            continue
        day = central_date_from_iso(row.get("commence_time"))
        if day is not None and start <= day <= end:
            found.add(day.isoformat())
    return sorted(found)


def _row_commence_date(row: Mapping[str, Any]) -> str:
    """The row's UTC commence date (`YYYY-MM-DD`), or '' when it has none."""
    text = str(row.get("commence_time") or "").strip()[:10]
    return text if len(text) == 10 and text[4] == "-" and text[7] == "-" else ""


def _row_kickoff_shard_date(row: Mapping[str, Any]) -> str:
    """The CENTRAL kickoff date the quote writers file the row under (`odds_book_quotes.kickoff_shard_date`), or ''."""
    try:
        from syndicate.features.shared.odds_book_quotes import kickoff_shard_date

        return str(kickoff_shard_date(row) or "")
    except Exception:  # noqa: BLE001
        return ""


def _row_quote_group(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The row's `_index_last_seen` group key -- built exactly as
    `_classify_stale_row` builds its lookup, so "this file holds the group" and
    "the classifier finds the group" cannot disagree."""
    return tuple(_fold_group_term(f, row.get(f)) for f in _QUOTE_GROUP_FIELDS)


def _drop_market_gone_rows(rows: Any, selected_date: Any, shortlist: Any = None) -> Any:
    """Remove rows the FEED HAS STOPPED QUOTING. `[user 2026-08-30: "Drop them"]`

    A `market_gone` row advertises a price no book is offering. Serving it is
    worse than serving nothing: it is unbettable, and until now it outranked
    rows you can actually bet.

    --------------------------------------------------------------------------
    WHY THIS DROPS ONLY `market_gone` AND NOT "STALE"
    --------------------------------------------------------------------------

    The obvious version of this -- drop rows past some age -- would have deleted
    most of the board. Measured on the 13:56:30Z board, 1,565 rows, with the
    classifier over the live state files:

        soccer   stale= 289  sidecar=   9min   market_gone 288
        mlb      stale= 304  sidecar= 152min   as_fresh_as_sweep 304
        ncaaf    stale= 192  sidecar= 540min   as_fresh_as_sweep 192
        wnba     stale= 360  sidecar= 168min   as_fresh_as_sweep 359

    **855 of 1,145 "stale" rows are AS FRESH AS THE SWEEP ITSELF.** NCAAF's
    sidecar is nine HOURS old, so a nine-hour-old NCAAF row is the freshest
    price that exists for it. An age rule deletes every NCAAF and WNBA row on
    the board and calls it a cleanup.

    `market_gone` is the discriminating fact and age cannot express it: soccer's
    sidecar is nine MINUTES, so those 288 groups are absent from a capture that
    is demonstrably running. That is a dead market; a slow sweep is not.

    --------------------------------------------------------------------------
    Reversible without a deploy: `SYNDICATE_DROP_MARKET_GONE_ROWS=0`.
    Never raises -- on any failure the rows are returned untouched, because
    serving a stale row is a smaller harm than serving an empty board.
    """
    if not isinstance(rows, list) or not rows:
        return rows
    try:
        import os as _os

        raw = str(_os.environ.get("SYNDICATE_DROP_MARKET_GONE_ROWS") or "").strip().lower()
        if raw in {"0", "false", "no", "off"}:
            return rows

        from datetime import datetime, timezone

        from syndicate.features.shared.odds_book_quotes import read_quote_last_seen

        now = datetime.now(timezone.utc)
        now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        selected = str(selected_date or "")
        by_sport: dict[str, list] = {}
        for row in rows:
            if isinstance(row, Mapping):
                by_sport.setdefault(str(row.get("sport") or "").strip().lower(), []).append(row)

        kept: list = []
        dropped: dict[str, int] = {}
        relooked_kept: dict[str, int] = {}
        for slug, sport_rows in by_sport.items():
            # One view per state FILE, built only when a row needs it:
            # (last_seen, reference_age, group_index), None for "no evidence",
            # or "unreadable".
            views: dict[str, Any] = {}

            def _view(date: str, slug: str = slug, views: dict[str, Any] = views) -> Any:
                if date in views:
                    return views[date]
                try:
                    last_seen = read_quote_last_seen(slug, date)
                except Exception:  # noqa: BLE001
                    views[date] = "unreadable"
                    return views[date]
                if not last_seen:
                    # No state file is NOT evidence a market is gone.
                    views[date] = None
                    return None
                try:
                    newest_age, reference_age = _sweep_reference_age(last_seen, now)
                except Exception:  # noqa: BLE001
                    views[date] = "unreadable"
                    return views[date]
                group_index = _index_last_seen(last_seen)
                if not group_index:
                    # A state file with entries but NO PARSEABLE KEYS is a broken
                    # file, not a dead market -- and it would classify every row as
                    # `market_gone`, because "no sibling was seen" is exactly what an
                    # empty index says. Found by a test whose premise was that this
                    # produced an `unknown_*` label; it does not, it produces a
                    # confident mass drop. Keep everything and say why.
                    print(
                        f"[layer2_shortlist] MARKET_GONE_DROP_SKIPPED sport={slug} "
                        f"reason=state_file_has_no_parseable_keys entries={len(last_seen)} date={date}",
                        flush=True,
                    )
                    views[date] = None
                    return None
                # The branch-ran instrument: `reference_age_s` above `newest_age_s`
                # means a partial pass no longer decides what counts as stale.
                print(
                    f"[layer2_shortlist] MARKET_GONE_REFERENCE sport={slug} date={date} "
                    f"keys={len(last_seen)} newest_age_s={int(newest_age)} "
                    f"reference_age_s={int(reference_age)} coverage={_MARKET_GONE_REFERENCE_COVERAGE}",
                    flush=True,
                )
                # The 4th element is the row-age side of the same read (`#802`): a row is judged on when THIS file
                # last looked at its own book and line, not only on the age its grid read gave it minutes ago.
                views[date] = (last_seen, reference_age, group_index, _index_own_looks(last_seen))
                return views[date]

            for row in sport_rows:
                quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
                seen = quote.get("quote_seen_age_seconds") if isinstance(quote, Mapping) else None
                if not isinstance(seen, (int, float)) or isinstance(seen, bool) or float(seen) < 900:
                    kept.append(row)
                    continue
                # WHICH FILE JUDGES THE ROW. Game markets are FILED BY COMMENCE
                # DATE (`fetch_soccer_oddsapi_props_local.py` groups by
                # `commence_time`); player props by capture date. Measured
                # 2026-09-16: the 09-16 soccer file held corners/btts/h2h keys for
                # the 4 fixtures commencing 09-16 and none for the 90 weekend
                # fixtures on the same shortlist. A file is only a judge if it
                # HOLDS the row's group -- each with its own sweep reference, so
                # today's fresh pass cannot age a weekend market (merging the two
                # files did exactly that when today's cohort was the larger half).
                # If no file holds the group, the commence-date file judges (the
                # selected date's when the row has none), which is the old "no
                # sibling was seen" case.
                commence = _row_commence_date(row)
                # PLUS THE CENTRAL KICKOFF DATE (`#802`), which is what the NFL/NCAAF prop writers file by
                # (`odds_book_quotes.kickoff_shard_date`). For a kickoff after 6 PM CST the UTC date is the NEXT day,
                # so neither the UTC file nor the board's date held the row's group: measured 2026-11-14, 133 of 1,224
                # served NFL rows (SNF 01:20Z, MNF 01:15Z) were judged by a file without their group, which reads as
                # "no sibling seen" -> `market_gone` once stale. Only ADDED: a file judges only if it holds the group.
                dates = [commence] if commence else []
                for extra in (_row_kickoff_shard_date(row), selected):
                    if extra and extra not in dates:
                        dates.append(extra)
                candidate_views = [_view(date) for date in dates]
                if any(view == "unreadable" for view in candidate_views):
                    kept.append(row)
                    continue
                present = [view for view in candidate_views if view is not None]
                if not present:
                    kept.append(row)
                    continue
                group = _row_quote_group(row)
                judges = [view for view in present if group in view[2]] or present[:1]
                labels = []
                relooked = False
                for view in judges:
                    # SAME READ AS THE REFERENCE (`#802`). The grid age is from before any pull that landed during
                    # this build; the judging file says whether that pull looked at this row's own book and line.
                    own_age = _row_own_look_age(row, view[3], now)
                    if own_age is not None and own_age < float(seen):
                        relooked = True
                        if own_age < 900:
                            labels.append("relooked_in_judging_file")
                            continue
                        labels.append(_classify_stale_row(row, view[0], now_iso, view[1], view[2], row_seen_age=own_age))
                    else:
                        labels.append(_classify_stale_row(row, view[0], now_iso, view[1], view[2]))
                # ONLY `market_gone`, and only when EVERY judge says so. Every
                # other label -- including every `unknown_*` -- keeps the row. An
                # unclassifiable row is not evidence of a dead market, and
                # defaulting the unknown case to DROP is how a diagnostic gap
                # becomes silent data loss.
                if all(label == "market_gone" for label in labels):
                    dropped[slug] = dropped.get(slug, 0) + 1
                    continue
                if relooked:
                    # Kept BECAUSE of the same-read age: what the old rule would have judged on the grid age alone.
                    if all(
                        _classify_stale_row(row, view[0], now_iso, view[1], view[2]) == "market_gone" for view in judges
                    ):
                        relooked_kept[slug] = relooked_kept.get(slug, 0) + 1
                kept.append(row)

        if dropped:
            print(
                "[layer2_shortlist] MARKET_GONE_DROPPED "
                + " ".join(f"{s}={n}" for s, n in sorted(dropped.items()))
                + f" total={sum(dropped.values())} of {len(rows)}",
                flush=True,
            )
        else:
            # A zero is a reading too -- "ran and found none" must not look the
            # same as "never ran".
            print(f"[layer2_shortlist] MARKET_GONE_DROPPED none of {len(rows)}", flush=True)
        # The branch-ran instrument for `#802`, ALWAYS printed: rows the grid age alone would have dropped and the
        # judging file's own look at them kept. Its own line, so a `<sport>=N` reader of the DROPPED line cannot
        # pick these numbers up. Large right after a pull lands mid-build; 0 between pulls.
        print(
            "[layer2_shortlist] MARKET_GONE_RELOOKED_KEPT "
            + (" ".join(f"{s}={n}" for s, n in sorted(relooked_kept.items())) or "none")
            + f" total={sum(relooked_kept.values())} of {len(rows)}",
            flush=True,
        )
        if isinstance(shortlist, dict):
            shortlist["rows_market_gone_dropped"] = sum(dropped.values())
            shortlist["rows_market_gone_dropped_by_sport"] = dropped
            shortlist["rows_market_gone_relooked_kept_by_sport"] = relooked_kept
        return kept
    except Exception as exc:  # noqa: BLE001
        print(f"[layer2_shortlist] MARKET_GONE_DROP_FAILED {type(exc).__name__}: {exc}", flush=True)
        return rows


def _report_stale_row_causes(rows: Any, selected_date: Any) -> None:
    """Attribute EVERY never-refreshing row to a cause. `#569`.

    **THE `per_sport=3` CAP THIS USED TO CARRY WAS REMOVED 2026-08-30, and it
    was the blind spot rather than a saving.** It classified the 3 worst rows
    per sport, so the emitted line read
    `soccer[stale=288 ... market_gone=3]` -- which a reader (this one included)
    takes as "3 of 288 explained" when it means "3 of 3 SAMPLED". The counts
    could never sum to `stale=`, so the line could not answer the only question
    worth asking of a staleness tail: does it have ONE cause or several?

    Lifted by hand against the live 22,544-entry soccer state file: **288 of 288
    `market_gone`, 100%** -- a single cause, structurally invisible at n=3.

    Now every stale row is classified and **the counts SUM to `stale=`**, which
    is the property that makes the line self-checking: if they ever disagree, a
    row fell through the classifier rather than being labelled `unknown_*`.

    Affordable because `_index_last_seen` replaced the per-row rescan of the
    state file -- classifying all of them now costs less than the old three.
    The distribution stays on `QUOTE_AGE_SERVED`; this answers WHY.

    Never raises, and every failure mode reports as its own `unknown_*` label
    rather than defaulting into `market_gone` -- a diagnostic that guesses when
    it cannot tell is worse than one that says so, because the guess is what
    gets quoted back.
    """
    try:
        if not isinstance(rows, list) or not rows:
            return
        from datetime import datetime, timezone

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        worst: dict[str, list[tuple[float, Mapping[str, Any]]]] = {}
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            quote = row.get("quote")
            if not isinstance(quote, Mapping):
                continue
            seen = quote.get("quote_seen_age_seconds")
            if not isinstance(seen, (int, float)) or isinstance(seen, bool):
                continue
            if float(seen) < 900:
                continue  # only rows a reader would call stale
            slug = str(row.get("sport") or row.get("sport_slug") or "?").strip().lower() or "?"
            worst.setdefault(slug, []).append((float(seen), row))
        if not worst:
            print("[layer2_shortlist] STALE_ROW_CAUSE none_over_900s", flush=True)
            return

        from syndicate.features.shared.odds_book_quotes import read_quote_last_seen

        parts: list[str] = []
        for slug, entries in sorted(worst.items()):
            entries.sort(key=lambda kv: kv[0], reverse=True)
            try:
                last_seen = read_quote_last_seen(slug, str(selected_date or ""))
            except Exception:
                parts.append(f"{slug}:unknown_no_state_file={len(entries)}")
                continue
            if not last_seen:
                parts.append(f"{slug}:unknown_empty_state_file={len(entries)}")
                continue
            # The sidecar's OWN freshness, computed once per sport. Reported on
            # the line whether or not it changes the labels: a reader must be
            # able to see that a sport was judged against a live file.
            sidecar_age: float | None = None
            try:
                newest = max(last_seen.values())
                parsed = datetime.fromisoformat(str(newest).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                sidecar_age = max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds())
            except Exception:
                sidecar_age = None

            # EVERY stale row, not the worst `per_sport`. The cap was the whole
            # blind spot: `soccer[stale=288 ... market_gone=3]` reads as "3 of
            # 288 explained" and is actually "3 of 3 SAMPLED", so the line
            # could never say whether the tail had one cause or five. Measured
            # 2026-08-30 once the cap was lifted by hand: **288 of 288
            # `market_gone`, 100%** -- one cause, invisible at n=3.
            #
            # Affordable because `_index_last_seen` replaced the per-row rescan;
            # see its docstring for the 6.5M-iteration figure this avoids.
            group_index = _index_last_seen(last_seen)
            # Same read for the row's age as for the sidecar's (`#802`), so a row the drop kept because this file
            # re-looked at it is not counted here as `market_gone` on its pre-pull grid age.
            own_index = _index_own_looks(last_seen)
            now_dt = datetime.now(timezone.utc)
            counts: dict[str, int] = {}
            for _age, row in entries:
                own_age = _row_own_look_age(row, own_index, now_dt)
                label = _classify_stale_row(
                    row, last_seen, now_iso, sidecar_age, group_index,
                    row_seen_age=own_age if own_age is not None and own_age < _age else None,
                )
                counts[label] = counts.get(label, 0) + 1
            age_txt = "unknown" if sidecar_age is None else f"{sidecar_age:.0f}s"
            parts.append(
                f"{slug}[stale={len(entries)} worst={entries[0][0]:.0f}s sidecar={age_txt} "
                + ",".join(f"{k}={v}" for k, v in sorted(counts.items()))
                + "]"
            )
        print("[layer2_shortlist] STALE_ROW_CAUSE " + " ".join(parts), flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[layer2_shortlist] STALE_ROW_CAUSE_FAILED {type(exc).__name__}: {exc}", flush=True)


def _report_served_quote_ages(rows: Any) -> None:
    """Report how old the QUOTES on the published board were AT PUBLISH TIME.

    THE QUESTION THIS EXISTS TO ANSWER, asked by syndicate-43 on 2026-08-26 and
    which nothing in this repo could answer: **when the board looks stale, is
    the BOARD stale or is the QUOTE stale?**

    Everything the `board-staleness-visibility` lane measured was artifact
    PUBLICATION time -- `written_at` on the chip artifact, artifact stamps on
    `state_meta`. None of it touches the age of the quote INSIDE the artifact.
    A board republished every 60 seconds carrying twenty-minute-old venue
    quotes reads fresh on every one of those instruments: recent `written_at`,
    recent `published_at`, `is_fresh` true, no stale badge. That failure mode
    was invisible, and it is exactly the one a direct Kalshi/Polymarket feed
    would fix while a publication fix would not.

    **BOTH CLOCKS, REPORTED SEPARATELY, because they answer different questions**
    -- `_row_quote_age_seconds`'s own docstring (`layer2_board.py`, `#370`)
    establishes this with production measurements, and collapsing them here
    would throw away the distinction it was written to draw:

        seen_age   how long since WE LOOKED at this market
        book_age   how long since the PRICE MOVED

    Its 2026-08-11 reading: wnba `book` median 376.2m against `seen` median
    68.5m. A motionless market ages without limit on the book clock while our
    observation of it stays current, so `book_age` alone would read as an
    outage that is not there -- and `seen_age` alone would miss a feed that has
    genuinely stopped.

    **HOW TO READ IT.** These ages are measured at PUBLISH time, so `seen_p50`
    is how old our observation already was at the instant the board shipped.
    Set against the publish cadence (`written_at` age at serve, ~60s):

        seen_p50 small  + board looks stale  -> PUBLICATION. This lane's ground.
        seen_p50 large  + board looks fresh  -> UPSTREAM. The direct-feed case.

    Read-only over rows this function does not own. `layer2_board.py` belongs to
    the OPEN lane `layer2-sim-view-and-live-projection`, so the fields are read
    from the row contract here rather than computed there. Never raises: an
    instrument must not be able to take down the build it measures.
    """
    try:
        if not isinstance(rows, list) or not rows:
            return
        seen: list[float] = []
        book: list[float] = []
        no_clock = 0
        worst_seen_sport: dict[str, float] = {}
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            quote = row.get("quote")
            if not isinstance(quote, Mapping):
                no_clock += 1
                continue
            got = False
            raw_seen = quote.get("quote_seen_age_seconds")
            if isinstance(raw_seen, (int, float)) and not isinstance(raw_seen, bool):
                seen.append(float(raw_seen))
                got = True
                slug = str(row.get("sport_slug") or row.get("sport") or "?").strip().lower() or "?"
                if float(raw_seen) > worst_seen_sport.get(slug, -1.0):
                    worst_seen_sport[slug] = float(raw_seen)
            raw_book = quote.get("book_age_seconds")
            if isinstance(raw_book, (int, float)) and not isinstance(raw_book, bool):
                book.append(float(raw_book))
                got = True
            if not got:
                no_clock += 1

        seen_stats = _quote_age_percentiles(seen)
        book_stats = _quote_age_percentiles(book)

        def _fmt(label: str, stats: tuple[float, float, float] | None, count: int) -> str:
            if stats is None:
                # ABSENT, never zero. A zero here would read as "our observation
                # is current", which is the opposite of "we have no clock".
                return f"{label}_n={count} {label}_p50=absent {label}_p90=absent {label}_max=absent"
            p50, p90, worst = stats
            return (
                f"{label}_n={count} {label}_p50={p50:.0f} "
                f"{label}_p90={p90:.0f} {label}_max={worst:.0f}"
            )

        worst_by_sport = " ".join(
            f"{slug}={age:.0f}"
            for slug, age in sorted(worst_seen_sport.items(), key=lambda kv: kv[1], reverse=True)
        )
        print(
            "[layer2_shortlist] QUOTE_AGE_SERVED at=publish "
            f"rows={len(rows)} no_clock={no_clock} "
            + _fmt("seen", seen_stats, len(seen)) + " "
            + _fmt("book", book_stats, len(book))
            + (f" worst_seen_by_sport {worst_by_sport}" if worst_by_sport else ""),
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"[layer2_shortlist] QUOTE_AGE_SERVED_FAILED {type(exc).__name__}: {exc}",
            flush=True,
        )


def _reprice_grid_from_venues(grid: Any, sport: Any, selected_date: Any) -> dict:
    """Move a sport's grid onto the live venues, and never take the board down.

    Extracted from the enrichment tuple only so the import stays local: a
    `venue_quote_fanin` that is a deploy behind must cost this sport's re-price
    and nothing else. The caller's own try/except would catch the raise, but it
    would record `{"error": "ImportError"}` with no name in it, and "the module
    is missing" and "the venue refused" need different fixes.
    """
    try:
        from syndicate.features.shared.venue_quote_fanin import (
            apply_venue_quotes_to_grid,
        )
    except ImportError as exc:  # pragma: no cover - deploy-skew guard
        return {"supported": False, "error": f"ImportError: {exc}"}
    try:
        return apply_venue_quotes_to_grid(grid, sport, str(selected_date or ""))
    except Exception as exc:  # noqa: BLE001 - a venue failure is not a board failure
        return {"error": f"{type(exc).__name__}: {exc}"}


def _live_chip_count(chips: Any) -> int | None:
    """Games this date's scoreboard calls live, or None when there were no chips.

    `layer2-prior-date-live-carryover`: the worker keeps rebuilding a date that
    has rolled out of its board window only while something on it is in play,
    and rows alone cannot say that -- a live game whose rows all failed the gate
    reads like a finished one. None, not 0, for an empty chip list: an unbuilt
    scoreboard is not a scoreboard with nothing live on it.
    """
    if not chips:
        return None
    return sum(
        1 for chip in chips if isinstance(chip, Mapping) and str(chip.get("state") or "").strip().lower() == "live"
    )


def _profiled_by_date(env_var: str, *, label: str):
    """Profile the decorated build iff `env_var` names its date (or `all`).

    [2026-09-18, lane board-build-stage-slowdown] `branch_profiler.profile_branch`
    around the whole call. It is the instrument `SYNDICATE_CANDIDATE_COLLECTION_PROFILE`
    and `SYNDICATE_CONSUME_SPORT_PROFILE` already give the stages before Layer 2.
    A DECORATOR rather than a `with` or a renamed body, so the body is not
    re-indented and keeps its name. `functools.wraps` keeps `__wrapped__`, so
    `inspect.getsource`, and the AST and source wiring tests that read this
    function by name, still see the real body. OFF by default, since cProfile
    costs 1.3-2x.
    """

    def decorate(build):
        @functools.wraps(build)
        def profiled(selected_date, *args, **kwargs):
            from syndicate.features.shared.branch_profiler import profile_branch

            with profile_branch(env_var, str(selected_date or "all"), label=label):
                return build(selected_date, *args, **kwargs)

        return profiled

    return decorate


def _reports_book_quote_cache_stats(build):
    """After each Layer 2 build, print what the book-quote LATEST cache cost.

    [2026-09-18, lane board-build-stage-slowdown] `BOOK_QUOTES_LATEST_STATS` covers
    everything since the previous line: hits, misses, raw rows streamed on a
    miss, and the thread CPU they took. One Layer 2 build per board cycle makes
    that about one line per cycle, and it covers the candidate collection and
    overview readers too, which share the cache. Here rather than in the
    board loop because this function already runs once per build on every
    path (the full build and both fast paths). Never raises.
    """

    @functools.wraps(build)
    def reported(*args, **kwargs):
        try:
            return build(*args, **kwargs)
        finally:
            try:
                from syndicate.features.shared.odds_book_quotes import take_latest_cache_stats

                stats = take_latest_cache_stats()
                calls = int(stats.get("hits") or 0) + int(stats.get("misses") or 0)
                print(
                    "[layer2_shortlist] BOOK_QUOTES_LATEST_STATS "
                    f"date={args[0] if args else kwargs.get('selected_date')} since_s={stats.get('since_s')} "
                    f"calls={calls} hits={stats.get('hits')} misses={stats.get('misses')} "
                    f"raw_rows={stats.get('raw_rows')} reduced_rows={stats.get('reduced_rows')} "
                    f"miss_cpu_s={stats.get('miss_cpu_s')} miss_wall_s={stats.get('miss_wall_s')} "
                    f"by_sport={json.dumps(stats.get('by_sport') or {}, sort_keys=True)}",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001 -- an instrument must not cost the build
                print(f"[layer2_shortlist] BOOK_QUOTES_LATEST_STATS_FAILED {type(exc).__name__}: {exc}", flush=True)

    return reported


# `SYNDICATE_LAYER2_SPORT_TIMING=1` (lane `board-memory-owner`, 2026-12-08). The board
# build's largest stage is `layer2_shortlist_build`: 85 builds 08:45-13:50Z read a median
# 48.9 s (40% of wall), growing 37.3 -> 57.1 s from the first to the last five builds.
# About 44 s of it passes before its first log line, so no log names the sport or the
# section. This prints ONE line per build: pre-loop, per-sport (wall and thread CPU) and
# post-loop seconds. Unlike the profiler above it costs nothing measurable. Absent / off =
# the loop iterates `sport_slugs` itself and nothing is printed.
_SPORT_TIMING_ENV = "SYNDICATE_LAYER2_SPORT_TIMING"
_SPORT_TIMING = threading.local()


def _sport_timing_enabled() -> bool:
    return str(os.environ.get(_SPORT_TIMING_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


def _timed_sports(sport_slugs: Iterable[str]) -> Iterable[str]:
    """`sport_slugs` itself when the switch is off (or no build is being timed); else a
    generator that records each iteration's wall and thread-CPU seconds."""
    state = getattr(_SPORT_TIMING, "build", None)
    if state is None:
        return sport_slugs

    def _gen():
        state["loop_start"] = time.perf_counter()
        try:
            for slug in sport_slugs:
                wall0, cpu0 = time.perf_counter(), time.thread_time()
                try:
                    yield slug
                finally:
                    state["sports"].append(
                        (str(slug or "").strip().lower() or "?", time.perf_counter() - wall0, time.thread_time() - cpu0)
                    )
        finally:
            state["loop_end"] = time.perf_counter()

    return _gen()


def _reports_sport_timing(build):
    @functools.wraps(build)
    def timed(*args, **kwargs):
        if not _sport_timing_enabled():
            return build(*args, **kwargs)
        state = {"t0": time.perf_counter(), "sports": [], "loop_start": None, "loop_end": None}
        _SPORT_TIMING.build = state
        try:
            return build(*args, **kwargs)
        finally:
            _SPORT_TIMING.build = None
            try:
                end = time.perf_counter()
                loop_start = state["loop_start"] if state["loop_start"] is not None else end
                loop_end = state["loop_end"] if state["loop_end"] is not None else end
                per_sport = {
                    slug: {"wall_s": round(wall, 2), "cpu_s": round(cpu, 2)}
                    for slug, wall, cpu in sorted(state["sports"], key=lambda item: -item[1])
                }
                print(
                    "[layer2_shortlist] LAYER2_STAGE_TIMING "
                    f"date={args[0] if args else kwargs.get('selected_date')} total_s={end - state['t0']:.2f} "
                    f"pre_loop_s={loop_start - state['t0']:.2f} loop_s={loop_end - loop_start:.2f} "
                    f"post_loop_s={end - loop_end:.2f} per_sport={json.dumps(per_sport, sort_keys=False)}",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001 -- an instrument must not cost the build
                print(f"[layer2_shortlist] LAYER2_STAGE_TIMING_FAILED {type(exc).__name__}: {exc}", flush=True)

    return timed


# `SYNDICATE_LAYER2_SHORTLIST_PROFILE=all` (or a date) profiles a real build. The
# stage's cost per 1k candidates about doubled on uncontended builds 2026-09-17..18
# (2.3-3.4 s to 5.4 s), and logs cannot name the leaf.
@_reports_book_quote_cache_stats
@_reports_sport_timing
@_profiled_by_date("SYNDICATE_LAYER2_SHORTLIST_PROFILE", label="layer2_shortlist")
def build_layer2_shortlist(
    selected_date: str,
    sport_slugs: Iterable[str],
    *,
    max_grid_rows_per_sport: int | None = None,
    horizon_days: Any = _UNSET,
) -> dict[str, Any]:
    """Layer 1 grid -> ranked one-side candidates -> persisted shortlist.

    Never raises. A failure here must not take down the candidate pool: Layer 2
    is additive to a board that already works without it, and the whole point of
    wiring it into this function was to avoid a second heavy path.
    """
    from syndicate.features.shared.layer2_board import build_layer2_rows, select_shortlist

    # `#621` PHASE 4, THE LAST MILE. Install the MEASURED same-game correlation
    # for this date before any candidate is scored or sized.
    #
    # HERE because this is the first point that knows the date and runs before
    # every consumer: `compute_correlation` feeds the board badges, parlay
    # pricing and `bankroll_manager` BET SIZING, and it reads a process-wide
    # registry, so one install covers all ten of its call sites.
    #
    # Silent until the data exists -- the resolver answers `None` for every pair
    # until a `sim_*.json` carries a `joint` block, and that needs a sim RUN, not
    # just a deploy. `None` falls back to the hand-authored constant table, i.e.
    # exactly today's behaviour. It starts working by itself when the artifact
    # lands, which is why it is wired ahead of the data rather than after.
    try:
        from syndicate.features.shared.correlation_wiring import (
            format_report,
            install_measured_correlation,
        )

        # PRINTED UNCONDITIONALLY, including when nothing is installed. A
        # resolver that answers `None` for everything is indistinguishable from
        # one nobody wired up, and that ambiguity is the whole reason the
        # counters exist.
        print(format_report(install_measured_correlation(selected_date)), flush=True)
    except Exception as exc:
        print(
            "[correlation_wiring] MEASURED_CORRELATION installed=False "
            f"date={selected_date} error={type(exc).__name__}: {exc}",
            flush=True,
        )

    # LOADED ONCE, BEFORE ANY SPORT IS PROCESSED. See `_movement_from_opening`
    # for why this is not read per row: `#372` stalled the whole build by doing
    # exactly that with a ~20MB shard. This reads one small JSONL of the rows
    # THIS board published today.
    #
    # Read BEFORE `record_openings` appends today's rows, deliberately: movement
    # must compare against the FIRST time we published a row, not against the
    # copy being written this instant.
    # KEYED WITHOUT `line` AND `bookmaker`, AND THAT IS THE WHOLE POINT.
    #
    # `_opening_key` puts BOTH in the key, correctly, because CLV must not
    # collapse home -1.5 and home -2.5, nor two books' prices. But **movement
    # IS the detection of line and book change**, so joining on that key can
    # only ever match rows that did NOT move -- the metric becomes conditioned
    # on the absence of the thing it measures.
    #
    # MEASURED across two artifacts 20 minutes apart, 2026-08-16 21:01 -> 21:21:
    #
    #     stable key (event·market·player·segment·side) matched   20
    #     full key   (+ line + bookmaker)               matched   14
    #        of the 20: line changed 6, book changed 5, either 7
    #
    # So ~a third of matchable rows were dropped, and they were precisely the
    # rows with something to report. It also explains why steam never fired: a
    # sharp move is usually accompanied by a line move or a best-book switch,
    # which breaks the key and erases the evidence of the move.
    #
    # The opening RECORD already carries `line`, `price`, `bookmaker` and
    # `book_prices`, so nothing is lost by keying loosely and reading the
    # detail off the record -- `book_prices` is what still makes the price
    # comparison same-book even when the best book has changed.
    #
    # `_opening_key` itself is NOT changed: it is right for the settlement join
    # it was built for, and this is a different question asked of the same data.
    openings_index: dict[str, Any] = {}
    openings_by_line: dict[str, Any] = {}
    openings_error: str | None = None
    openings_records = 0
    try:
        from syndicate.features.shared.clv_opening_ledger import load_openings
        from syndicate.features.shared.layer2_board import index_openings

        _opening_records = [r for r in (load_openings(selected_date) or []) if isinstance(r, Mapping)]
        openings_records = len(_opening_records)
        # TWO INDEXES, FIRST WRITE WINS IN BOTH (lane `layer2-line-move-magnitude`).
        # `openings_index` is the earliest opening per bet on the LOOSE key --
        # how a genuine line move still finds its opening -- and is unchanged.
        # `openings_by_line` adds the first opening AT EACH LINE, so a row whose
        # own line was published before is compared with ITSELF. Collapsing to
        # the earliest alone put 59% of line-moved rows against a DIFFERENT
        # line's opening; see `layer2_board.index_openings`.
        openings_index, openings_by_line = index_openings(_opening_records)
    except Exception as exc:
        openings_error = f"{type(exc).__name__}: {exc}"

    # THE PRICE TRAIL AND THE ROW CONTEXT, LOADED ONCE HERE FOR THE SAME REASON
    # AS THE OPENINGS (lane `layer2-row-parity`): the card builder does no IO.
    # The trail draws each card's sparkline; the context carries the MLB write-ups
    # and the player ids the headshots need. The trail is read BEFORE
    # `record_price_trail` appends this build's points, exactly as the openings are.
    price_trail_index: dict[str, Any] | None = None
    price_trail_error: str | None = None
    try:
        from syndicate.features.shared.clv_price_trail import load_price_trail, price_trail_enabled

        if price_trail_enabled():
            price_trail_index = load_price_trail(str(selected_date or ""))
    except Exception as exc:
        price_trail_error = f"{type(exc).__name__}: {exc}"
    row_context: dict[str, Any] = {}
    try:
        from syndicate.features.shared.layer2_row_context import load_layer2_row_context

        row_context = load_layer2_row_context(selected_date)
    except Exception as exc:
        row_context = {"errors": {"import": f"{type(exc).__name__}: {exc}"}}

    # `#563`. PUBLISH THE CHIPS FIRST, BEFORE ANY SPORT IS INGESTED.
    #
    # This block used to sit at the BOTTOM of this function, beside the
    # chip-join telemetry that needs `cards`. Measured 2026-08-25/26: that put
    # the only write of the artifact the WEB serves roughly **21 minutes** after
    # boot -- `-fzb6v` booted 00:45:38Z and printed its first
    # `GAME_CHIPS_PUBLISHED` at 01:06:19Z. Over the same evening refresh-worker
    # took 15 deploys and logged 15 `SIGTERM` shutdowns with a **median uptime
    # of 1202 s (20.0 min)**, five of them under 8 minutes. So the median
    # instance died within a minute of its first publish, and five published
    # nothing at all: the scoreboard the user was looking at had been frozen for
    # ~20 minutes while the worker restarted, rebuilt from zero, and was killed
    # again. `WORKER_SHUTDOWN_KILLED_BOARD_BUILD frame=collect_candidates --
    # this build's work is lost and will restart from zero on the next boot`
    # fired three times saying exactly that.
    #
    # THE CHIPS DO NOT DEPEND ON ANY OF THE WORK THAT FOLLOWS. They are built
    # from the per-sport provider payloads, not from the grid, the candidates or
    # the cards -- so the ~21 minutes they used to wait bought nothing. Moving
    # them here makes the scoreboard survive a kill at minute 19, which is where
    # tonight's kills actually landed.
    #
    # DELIBERATELY NOT MOVING THE JOIN TELEMETRY. `chip_join_coverage` asks
    # whether a CARD can find its chip, so it cannot run before cards exist. It
    # stays at the bottom and reads `_published_chips` from here rather than
    # rebuilding, so the coverage line describes the chips web is actually
    # serving instead of a second, later build of them.
    #
    # WHOLLY GUARDED, as before: a bad slate, a missing league or a slow read
    # must leave the shortlist exactly as it found it.
    _published_chips: list[Any] = []
    try:
        from syndicate.features.shared.game_chip_scoreboard import (
            GAME_CHIP_DEFAULT_SPORTS,
            build_game_chips,
        )

        # `#545`. BUILT FOR THE FULL DEFAULT SPORT LIST, not just the sports on
        # today's board, because this build is also what the WEB SERVES. Scoping
        # it to the board's sports would mean a sport with no rows today loses
        # its scoreboard strip entirely -- and a chip-less strip is
        # indistinguishable from a sport with no games.
        #
        # `sport_slugs` is an Iterable and is consumed downstream, so it is NOT
        # read here: draining a generator to widen a set nobody widened would
        # take the board's sports away from the loop below. The default list is
        # a superset of what the board can carry anyway.
        _chip_sports = sorted(set(GAME_CHIP_DEFAULT_SPORTS))
        _published_chips = build_game_chips(selected_date, _chip_sports) or []
        try:
            from pipeline.intelligence_state import write_game_chips

            _published = write_game_chips(selected_date, _published_chips)
            print(
                f"[layer2_shortlist] GAME_CHIPS_PUBLISHED date={selected_date} "
                f"chips={len(_published_chips)} sports={len(_chip_sports)} "
                f"ok={bool(_published)} stage=pre_ingest",
                flush=True,
            )
        except Exception as _pub_exc:
            # Named, not silent. The web falls back to its own build, so this
            # degrades rather than breaks -- but a permanent failure here means
            # the request-path fan-out never actually went away, which is the
            # whole point of `#545`.
            print(
                f"[layer2_shortlist] GAME_CHIPS_PUBLISH_FAILED date={selected_date} "
                f"error={type(_pub_exc).__name__}: {_pub_exc}",
                flush=True,
            )
    except Exception as _chip_exc:  # pragma: no cover - never costs the board
        print(
            f"[layer2_shortlist] GAME_CHIPS_BUILD_UNAVAILABLE date={selected_date} "
            f"error={type(_chip_exc).__name__}: {_chip_exc}",
            flush=True,
        )

    opportunities: list[dict[str, Any]] = []
    per_sport_stats: dict[str, Any] = {}

    for sport_slug in _timed_sports(sport_slugs):
        sport = str(sport_slug or "").strip().lower()
        if not sport:
            continue
        try:
            from syndicate.features.shared.board_enrichment import (
                attach_game_state,
                attach_margin_model,
                attach_projections,
            )

            # THE LIVE JOINS ARE IMPORTED SEPARATELY AND OPTIONALLY.
            #
            # Same cross-file hazard as the card builder below: if
            # `board_enrichment.py` on this worker predates them, naming them in
            # the import block above turns an ImportError into the loss of THIS
            # SPORT'S ENTIRE ENRICHMENT -- game state, projections and margin
            # model all die with it, because they share the try. A missing live
            # tier should cost the live tier and nothing else.
            #
            # They are on every service today (verified 2026-08-16), so this
            # guards a future rollback rather than a present gap. It is here
            # because `c324447d` proved these files do not move together.
            try:
                from syndicate.features.shared.board_enrichment import (
                    attach_live_game_state_from_lens,
                    attach_live_gamelines_for_sport,
                    attach_live_projections_for_sport,
                )
            except ImportError:
                attach_live_game_state_from_lens = None  # type: ignore[assignment]
                attach_live_gamelines_for_sport = None  # type: ignore[assignment]
                attach_live_projections_for_sport = None  # type: ignore[assignment]
            from syndicate.features.shared.book_grid import build_book_grid
            from syndicate.features.shared.odds_book_quotes import read_book_quotes_latest, read_quote_last_seen

            # WINDOW-SCOPED, NOT SINGLE-DATE (`#379`).
            #
            # Measured live 2026-08-12: soccer reported `quote_rows: 0` to Layer 2
            # while its Layer 1 board served 3,298 rows with a 60-minute seen-age.
            # Both readings were current and they contradicted each other.
            #
            # Soccer shards by KICKOFF date, not capture date, so today's captures
            # land in `2026-08-15.jsonl`, `2026-08-16.jsonl` and beyond -- and
            # `2026-08-12.jsonl` really is empty, because almost nothing kicks off
            # today. Asking one date for a sport that does not store by that date
            # returns nothing forever, not just on quiet days. Layer 1 has scoped
            # by `resolve_window_dates` since `#329`; Layer 2 never did, so soccer
            # could not reach it on ANY day.
            #
            # Single-date sports resolve to a one-element window, so this is a
            # no-op for mlb/nba/wnba/nhl/ncaab and additive for nfl (5) and
            # ncaaf (3), whose fixtures also span days.
            from syndicate.features.shared.layer1_board import resolve_window_dates

            window_dates = resolve_window_dates(sport, selected_date, window="slate") or [selected_date]
            quote_rows = []
            dates_with_rows: list[str] = []
            # A CORRUPT SHARD AND AN EMPTY ONE MUST NOT RENDER AS THE SAME ZERO.
            #
            # `#379` wrapped this read in a per-date `try/except: continue` so one
            # bad date could not lose the other six -- correct, and still the
            # behaviour below. But the exception it swallows used to propagate to
            # the whole-sport handler, which records `{"error": ...}` into
            # `per_sport_stats` (:387). Nothing recorded it after that, so a sport
            # whose shard raised on EVERY date reported a clean `quote_rows: 0`
            # and was indistinguishable from a sport with no slate.
            #
            # Caught by `test_one_sport_failing_does_not_lose_the_others`, which
            # asserts both halves: the other sport survives AND the failure is
            # visible. The first half passed throughout; only the reporting was
            # lost.
            read_errors: dict[str, str] = {}
            for window_date in window_dates:
                try:
                    # `#435`. LATEST-PER-KEY. `build_book_grid` below already
                    # keeps only the freshest row per key (`book_grid.py:156`,
                    # `:225`) and its reduce key equals `_KEY_FIELDS`, so the
                    # grid cannot tell this from the full shard -- verified
                    # byte-for-byte against the real 207MB 2026-08-09 shard.
                    #
                    # This loop is why it matters here most: it EXTENDS across a
                    # window, so NFL accumulated five shards at once.
                    chunk = read_book_quotes_latest(sport, window_date)
                except Exception as exc:
                    # Recorded, then skipped -- resilience unchanged.
                    read_errors[str(window_date)] = f"{type(exc).__name__}: {exc}"
                    continue
                if chunk:
                    quote_rows.extend(chunk)
                    dates_with_rows.append(window_date)
            if not quote_rows:
                # #296. Zero quotes means one of two things and they must not
                # look alike: the sweep has NOT RUN YET, or it ran and the sport
                # has no slate. The board is quote-driven, so a sport in the
                # first state does not degrade -- it VANISHES, which is
                # indistinguishable from being broken.
                #
                # Measured 2026-08-09 02:58Z: MLB had 15 scheduled games and no
                # quote log at all, because MLB capture for a date begins
                # ~06:43Z (first captured_at on the 08-08 log). So for ~6 hours
                # nightly the biggest sport is simply missing from the board
                # with no marker -- exactly when someone is most likely looking.
                #
                # The schedule is known hours before the odds are, so the chip
                # count is what separates the two. Asked with an empty grid: it
                # loads the same chips and reports `rows_matched: 0`, which is
                # the honest answer here.
                try:
                    scheduled = int(
                        (attach_game_state([], sport=sport, selected_date=selected_date) or {}).get("chips") or 0
                    )
                except Exception:
                    scheduled = 0
                per_sport_stats[sport] = {
                    "quote_rows": 0,
                    "grid_rows": 0,
                    "opportunities": 0,
                    "scheduled_games": scheduled,
                    # WHICH dates were asked. A zero against a 7-day window is a
                    # different fact from a zero against one date, and the old
                    # payload could not tell them apart.
                    "window_dates": list(window_dates),
                    # A zero must be attributable -- same contract as
                    # `rows_stale_kickoff` and audit_slate_coverage's THIN.
                    "sweep_state": "pending" if scheduled > 0 else "no_slate",
                }
                if read_errors:
                    # `error` is the key the whole-sport handler (:387) uses, so a
                    # consumer checks one key regardless of where the failure was
                    # caught. `read_errors` keeps the per-date detail, because
                    # "one date of seven failed" and "all seven failed" are
                    # different operational facts.
                    per_sport_stats[sport]["error"] = (
                        f"quote read failed for {len(read_errors)} of "
                        f"{len(window_dates)} window dates: "
                        + "; ".join(f"{d} -> {e}" for d, e in sorted(read_errors.items()))
                    )
                    per_sport_stats[sport]["read_errors"] = dict(read_errors)
                continue
            # Last-seen turns the grid's single age into two: time since the
            # price MOVED, and time since we LOOKED. Only the second is
            # staleness, and scoring was discounting stable markets for the
            # first. Empty for dates whose state predates the tracking, which
            # leaves `seen_age_seconds` absent and the old behaviour intact.
            last_seen_error: str | None = None
            try:
                # `#569`. MERGED ACROSS THE SAME DATES THE ROWS CAME FROM, and
                # reading only `selected_date` here was a real defect.
                #
                # `quote_rows` above EXTENDS across `window_dates` -- its own
                # comment says so ("NFL accumulated five shards at once") -- while
                # this read covered ONE date. Every row from any other window date
                # therefore had no entry, so `_seen_age_seconds` returned None,
                # and a row with no clock is INVISIBLE to
                # `drop_superseded_lines`: that guard requires `seen_age_seconds`
                # on the row AND on its group's freshest, by design, because
                # pruning on absence would empty the board.
                #
                # So a line the market had moved off could never be dropped on a
                # forward date. MEASURED 2026-08-26 21:17:19Z, one grid build:
                # `SUPERSEDED_SURVIVORS no_seen_age=7553` against
                # `SUPERSEDED_LINES_DROPPED kept=15672` -- 48% of the grid
                # carrying no clock, and every one of them exempt from the guard.
                # The same absence also pins `_freshness_factor` at its harshest
                # discount for those rows.
                #
                # NEWEST WINS on a key seen on more than one date: this answers
                # "when did we last look at this market", and the latest look is
                # the answer regardless of which shard recorded it.
                last_seen = {}
                for _seen_date in (dates_with_rows or [selected_date]):
                    for _key, _stamp in (read_quote_last_seen(sport, str(_seen_date)) or {}).items():
                        if _stamp and _stamp > last_seen.get(_key, ""):
                            last_seen[_key] = _stamp
            except Exception as exc:
                # Swallowing this is correct -- last-seen is an enhancement and
                # its absence must not fail the build -- but swallowing it
                # SILENTLY is not. Measured 2026-08-09: `quote_seen_age_seconds`
                # was null on 200/200 served rows and `freshness_factor` sat at
                # 0.25 (the harshest discount) on every one, and nothing in the
                # payload could distinguish "the sidecar never reached this
                # service" from "it loaded and matched nothing".
                last_seen = {}
                last_seen_error = f"{type(exc).__name__}: {exc}"
            grid = build_book_grid(quote_rows, max_rows=max_grid_rows_per_sport, last_seen=last_seen)

            # ENRICH BEFORE RANKING. Without these three the persisted board is
            # unusable, and each failure is silent rather than empty:
            #
            #   game state  -> opportunity_gate reads `game_state`/`is_live`.
            #                  Absent, every row looks pregame and a SETTLED
            #                  MARKET CAN RANK.
            #   projections -> `edge_vs_market_pct`, the only probability-space
            #                  model view. Absent, `model_edge_pct` is null on
            #                  every row (#263) and blended_score falls back to
            #                  EV alone -- which under proportional devig is
            #                  `1/overround - 1`, IDENTICAL for every side of a
            #                  market. The board then ranks markets by hold and
            #                  picks a side by tie-break.
            #   margin      -> fair value for one-sided rows; without it they
            #                  carry none at all.
            #
            # Same functions the serve-time endpoint calls, so the board a user
            # reads and the board that is persisted cannot drift.
            #   live        -> the LIVE re-sim's number. Absent, every live row
            #                  on the board shows its PREGAME full-game
            #                  projection beside a live line, which is two
            #                  different quantities. Measured 2026-08-16 19:16Z:
            #                  54 live rows, all carrying
            #                  `projection.source = "game_simulation"` (pregame)
            #                  and none carrying a live one, because THESE TWO
            #                  JOINS WERE NEVER CALLED HERE -- they ran only for
            #                  the serve-time `/api/board/book-grid` endpoint.
            #                  That is the drift this loop's own comment below
            #                  says must not happen.
            enrichment: dict[str, object] = {}
            for step, fn in (
                ("game_state", lambda: attach_game_state(grid, sport=sport, selected_date=selected_date)),
                # `#523`. THE THIRD MISSING JOIN, and the comment above this loop
                # already names the shape: two joins "ran only for the serve-time
                # endpoint" and were added here. `attach_live_game_state_from_lens`
                # is the one that was left, and it is the one the other two depend
                # on.
                #
                # `book_grid_artifact.py:221` runs it and says why the POSITION
                # matters (`#413`): `live_edge_policy` decides whether a row may
                # carry an edge by reading `game.state`, so the correction has to
                # land while it can still change an answer. Same position here --
                # after the chip join, before projections.
                #
                # WHY IT WAS INVISIBLE, and why MLB never showed it: MLB's chips
                # are StatsAPI-derived and already carry a real live status, so
                # `attach_game_state` alone is enough and MLB's live tier worked.
                # Soccer's chips come from `_unsimulated_game`, which defaults
                # `status_state` to `"pre"` for every league the sim does not
                # cover -- nine of ten. Only this correction ever makes those rows
                # live, and it was not running.
                #
                # MEASURED 2026-08-22 23:58:21Z, the reading that found it:
                #
                #     LIVE_PROJECTION_JOIN sport=soccer considered=0 projected=0
                #                          lens_indexed=864 lens_live_games=6
                #
                # Six live matches indexed and ZERO rows considered.
                # `attach_live_gamelines` counts a row only after
                # `game.state in {live, in_progress}` (`live_gameline_join.py:807`),
                # so `considered=0` is not a join that priced nothing -- it is a
                # join no row reached. Soccer `live_rows` had been 0 on the board
                # across three separate readings while its quote age fell 32x.
                (
                    "live_game_state",
                    (
                        (lambda: attach_live_game_state_from_lens(grid, sport=sport, selected_date=selected_date))
                        if attach_live_game_state_from_lens is not None
                        else None
                    ),
                ),
                # PRICE BEFORE ANYTHING THAT READS PRICE.
                #
                # `7799abf9c` moved this ahead of `build_layer2_rows` so a row
                # the lane gate had already killed could still be rescued by a
                # venue quote. It was still too late for the four steps below,
                # and that left ONE ROW CARRYING TWO VINTAGES:
                #
                #   `best.price`            LIVE   (Polymarket / Kalshi)
                #   `cells` / `consensus`   PREGAME (OddsAPI, before first pitch)
                #
                # Every fair value on the row is de-vigged from the second pair
                # -- `_fair_by_side` from `cells`, `market_fair_prob_over` from
                # `consensus` -- and `live_gameline_join` then subtracts that
                # pregame fair from the LIVE re-sim's win probability. On a game
                # three runs in, that difference is mostly the gap between two
                # clocks, and `_MODEL_EDGE_MAX_POINTS` drops it. Measured
                # 2026-08-25 03:5xZ, and this is the guard working correctly:
                #
                #     LAYER2_BOARD_HEALTH sport=mlb rows=14 edged=10
                #     PAPER2_PLAN_WRITTEN venue=polymarket rows_in=14
                #       positions=0 venue_priced=12
                #       refusals={'no_model_edge_pct': 14}
                #
                # Ten rows carried an edge and none survived the bound. So the
                # re-price runs HERE: after the two state joins, which read no
                # price and are what tell it a game is live, and before every
                # step that reads one.
                (
                    "venue_reprice",
                    lambda: _reprice_grid_from_venues(grid, sport, selected_date),
                ),
                # `#587`. JOINED ACROSS THE SAME DATES THE ROWS CAME FROM.
                #
                # This is `#569`'s defect exactly, one join later and unfixed:
                # `quote_rows` EXTENDS across `window_dates` (see its own
                # comment above -- "NFL accumulated five shards at once"), so
                # the grid holds rows from every date in the window, while this
                # join asked for `selected_date` ALONE. Rows from any other
                # window date could not be projected, because the index built
                # for one date does not contain the other dates' games.
                #
                # NCAAF is where it is total rather than partial, and the
                # measurement is unambiguous:
                #
                #     PREGAME_PROJECTION_JOIN sport=ncaaf considered=None
                #       projected=0 reason=no NCAAF SmartSim2 projections for
                #       this date
                #
                #     /api/board/game-chips?date=2026-08-29
                #       total=250  ncaaf=0  {nfl: 16, soccer: 234}
                #
                # Zero NCAAF chips on its own opening Saturday, while NFL --
                # also out of season -- carries 16. NCAAF's slate window is 3
                # days and its games are 2-3 days out, so every NCAAF row in
                # the grid comes from a date that is NOT `selected_date`, and
                # the join therefore matched nothing on every single build.
                #
                # NOT AN NCAAF-ONLY FIX, deliberately. The same shape applies to
                # any sport whose window spans days -- nfl (5) and soccer -- and
                # `#569` already established that the correct scope for a
                # window-spanning grid is the window. Single-date sports
                # (mlb/nba/wnba/nhl/ncaab) resolve to a one-element window, so
                # this is a strict no-op for them.
                #
                # LAST DATE WINS ON A COLLISION, which cannot occur in practice:
                # a row belongs to exactly one kickoff date, so two dates'
                # indexes never claim the same row. Coverage counters are summed
                # rather than overwritten so the diagnostic still reports the
                # whole window.
                ("projections", lambda: _attach_projections_over_window(
                    grid, sport=sport, selected_date=selected_date, window_dates=window_dates
                )),
                ("margin_model", lambda: attach_margin_model(grid)),
                # Same functions the serve-time endpoint calls
                # (`_attach_book_grid_*` in `blueprints/intelligence.py`), for
                # the reason stated above the loop. Both read a PUBLISHED
                # snapshot and neither triggers a re-sim -- that path is
                # `refuse_if_compute_in_request_path` and belongs to
                # live-odds-worker's tick, so this stays a read.
                (
                    "live_projections",
                    (
                        (lambda: attach_live_projections_for_sport(grid, sport=sport, selected_date=selected_date))
                        if attach_live_projections_for_sport is not None
                        else None
                    ),
                ),
                (
                    "live_gamelines",
                    (
                        (lambda: attach_live_gamelines_for_sport(grid, sport=sport, selected_date=selected_date))
                        if attach_live_gamelines_for_sport is not None
                        else None
                    ),
                ),
            ):
                if fn is None:
                    # ABSENT, and say which absence it is. "not on this deploy"
                    # and "ran and matched nothing" need different fixes, and
                    # `#296`'s whole point is that they must not look alike.
                    enrichment[step] = {"supported": False, "reason": "not present on this deploy"}
                    continue
                try:
                    enrichment[step] = fn()
                except Exception as exc:  # never let enrichment break the build
                    enrichment[step] = {"error": f"{type(exc).__name__}"}

            # SAY, IN THE LOGS, WHY THE LIVE COLUMNS ARE BLANK.
            #
            # `attach_live_projections` already returns everything needed to
            # attribute a blank Live cell -- `rows_live_projected` against
            # `snapshot_rows_indexed`, plus the three named miss reasons -- and
            # it all went into the shortlist payload and nowhere else. So the
            # only way to answer "is the live re-sim reaching the board" was to
            # fetch and parse the served artifact, which is exactly the question
            # a user asks when they see an em dash next to a game in progress.
            #
            # The distinction this makes readable, and it is the whole point:
            #   projected == 0, indexed == 0  -> the LIVE LENS produced nothing
            #   projected == 0, indexed  > 0  -> the lens has rows, the JOIN missed
            #   projected  > 0, edged   == 0  -> joined, and declined to price
            # Those three have completely different fixes and, until now, one
            # identical symptom. Same contract as `#296`: a zero must be
            # attributable, never bare.
            #
            # print(), not logger.info -- CLAUDE.md: logger.info never reaches
            # Render's log collector from this process.
            try:
                live_stats = enrichment.get("live_projections")
                if isinstance(live_stats, Mapping) and live_stats.get("supported") is not False:
                    print(
                        f"[layer2_shortlist] LIVE_PROJECTION_JOIN sport={sport} "
                        f"considered={live_stats.get('rows_live_considered')} "
                        f"projected={live_stats.get('rows_live_projected')} "
                        f"edged={live_stats.get('rows_live_edged')} "
                        # `#539`. NEXT TO `edged`, never added to it. The two are
                        # different strengths of evidence -- a two-sided de-vig
                        # versus one book's measured hold -- and the whole point
                        # of the modelled path is that soccer's live tier could
                        # otherwise never carry a number. Printed even when zero,
                        # because "the rule is live and matched nothing" and "the
                        # rule is not deployed" must not look alike.
                        f"edged_modelled={live_stats.get('rows_live_edged_modelled')} "
                        f"prob_withheld={live_stats.get('rows_live_prob_withheld')} "
                        # `#762` (c): double-/triple-double rows shown live, never priced. Apart from `projected`.
                        f"display_only={live_stats.get('rows_live_display_only')} "
                        # `#762` (6): the part of `display_only` whose line the books had pulled.
                        f"display_only_pulled={live_stats.get('rows_live_display_only_pulled')} "
                        # `#762` (7): joined only through the engine's canonical player key (`Jr.`, nicknames).
                        f"player_alias={live_stats.get('rows_live_player_alias')} "
                        f"lens_indexed={live_stats.get('snapshot_rows_indexed')} "
                        f"lens_live_games={live_stats.get('live_games_in_snapshot')} "
                        f"miss_player={live_stats.get('miss_no_player')} "
                        f"miss_market={live_stats.get('miss_no_market_alias')} "
                        f"miss_line={live_stats.get('miss_no_line')} "
                        # The two causes `miss_market` used to absorb. The first
                        # production reading of this line (23:37Z 2026-08-21)
                        # was `miss_market=428` with player and line both 0,
                        # which named a vocabulary gap it could not actually
                        # distinguish from a line mismatch.
                        f"miss_line_match={live_stats.get('miss_no_line_match')} "
                        f"miss_not_live={live_stats.get('miss_player_not_live')} "
                        # `projected > 0, edged == 0` is the case this line
                        # could name but not explain -- measured on soccer
                        # 2026-08-22 16:46Z: 114 projected, 0 edged, 0
                        # prob_withheld. The withhold count and its per-reason
                        # split are where that answer lives, and neither was
                        # printed.
                        f"edge_withheld={live_stats.get('rows_live_edge_withheld')} "
                        f"edge_why={live_stats.get('edge_withheld_by_reason')} "
                        f"sample={live_stats.get('unmatched_samples')} "
                        # The soccer live path returns EARLY with a stated
                        # reason and none of the counters above, so every field
                        # on this line read `None` and the line said nothing.
                        # `reason` is where its answer lives.
                        f"reason={live_stats.get('reason')} "
                        f"soccer_live_games={live_stats.get('live_games')} "
                        f"soccer_rows_seen={live_stats.get('rows_seen')}",
                        flush=True,
                    )
            except Exception:
                # An instrument that can break the build is worse than none.
                pass

            # AND THE SAME FOR THE PREGAME TIER, which had no log line at all.
            #
            # `attach_projections` returns a full coverage payload per sport and
            # it went into the shortlist artifact and nowhere else -- so the only
            # way to answer "is the SIM reaching the board" was to fetch and
            # parse the served artifact. Soccer has been at
            # `rows_with_projection: 4` of ~1,142 for days and the shape of that
            # zero was never readable from the logs.
            #
            # Deliberately for EVERY sport, not soccer alone: the same blank
            # column, produced by the same absent join, currently looks
            # identical on all eight.
            try:
                proj_stats = enrichment.get("projections")
                if isinstance(proj_stats, Mapping) and proj_stats.get("supported") is not False:
                    # THE HALVES' OWN ATTRIBUTION, or the line is blind for any
                    # sport that splits its join.
                    #
                    # Measured 2026-09-29T00:53Z: NFL props served 23 of 98 rows
                    # with a projection and `PREGAME_PROJECTION_JOIN sport=nfl`
                    # read `considered=7049 projected=1694` with EVERY reason
                    # field `None` -- so a 76% miss had no attributable cause,
                    # while soccer's same line reported `unmatched_match=361
                    # unmatched_player=24 player_name_miss=24`.
                    #
                    # NOTHING WAS MISSING. `attach_nfl_prop_projections` already
                    # counts `unmatched_key_rows` / `no_probability_rows` /
                    # `no_line_rows` / `unsupported_market_rows`, and
                    # `_merge_nfl_coverage` DELIBERATELY nests both halves under
                    # `prop_coverage` / `game_coverage` so a prop rate is never
                    # diluted by game rows -- its docstring says the prop
                    # fraction "remains answerable". It was answerable and
                    # nothing asked: this emitter read those keys at the TOP
                    # level, where only the game half's keys live. Three
                    # correct-in-isolation pieces, one blind log line.
                    #
                    # Generic over the halves rather than `if sport == "nfl"`,
                    # so the next producer that nests cannot be dropped the same
                    # way -- and it prints NOTHING when a sport does not nest,
                    # which is every other sport today.
                    _halves = " ".join(
                        f"{_half}={_summarise_projection_half(proj_stats.get(_half))}"
                        for _half in ("prop_coverage", "game_coverage")
                        if isinstance(proj_stats.get(_half), Mapping)
                    )
                    print(
                        f"[layer2_shortlist] PREGAME_PROJECTION_JOIN sport={sport} "
                        f"considered={proj_stats.get('rows_considered')} "
                        f"projected={proj_stats.get('rows_with_projection')} "
                        f"with_prob={proj_stats.get('rows_with_true_probability')} "
                        f"matches_in_source={proj_stats.get('matches_in_source')} "
                        f"unmatched_match={proj_stats.get('unmatched_match_rows')} "
                        f"unmatched_player={proj_stats.get('unmatched_player_rows')} "
                        # The player bucket is now the LARGEST and had no
                        # attribution at all -- same contract the league split
                        # already meets one level up.
                        f"player_no_roster={proj_stats.get('player_miss_no_roster')} "
                        f"player_name_miss={proj_stats.get('player_miss_name')} "
                        # The fallback's yield and its refusals, together --
                        # a hit count with no ambiguity count is a claim
                        # without its error bar.
                        f"player_alias_hits={proj_stats.get('player_alias_hits')} "
                        f"player_alias_ambiguous={proj_stats.get('player_alias_ambiguous')} "
                        # THE 75% BUCKET, previously unattributed entirely.
                        f"unprojected_no_field={proj_stats.get('unprojected_no_field')} "
                        f"unprojected_by_market={proj_stats.get('unprojected_by_market')} "
                        f"matches_with_players={proj_stats.get('matches_with_players')} "
                        f"board_players={proj_stats.get('unmatched_player_sample')} "
                        f"sim_players={proj_stats.get('sim_roster_sample')} "
                        f"unsupported_market={proj_stats.get('unsupported_market_rows')} "
                        f"reason={proj_stats.get('reason')} "
                        f"error={proj_stats.get('error')} "
                        # Soccer-only attribution. Absent on other sports, which
                        # is why they print as None rather than being a second
                        # log line nobody greps for.
                        f"dates_read={proj_stats.get('dates_read')} "
                        f"leagues_indexed={proj_stats.get('leagues_indexed')} "
                        f"ambiguous_keys={proj_stats.get('ambiguous_team_keys')} "
                        f"rows_by_league={proj_stats.get('rows_by_league')} "
                        f"unmatched_by_league={proj_stats.get('unmatched_by_league')} "
                        f"unmatched_fixtures={proj_stats.get('unmatched_fixtures_count')} "
                        f"board_names={proj_stats.get('unmatched_fixture_sample')} "
                        f"sim_names={proj_stats.get('indexed_fixture_sample')}"
                        + (f" {_halves}" if _halves else ""),
                        flush=True,
                    )
            except Exception:
                pass

            # THE RE-PRICE'S OWN NUMBERS. It runs as an enrichment step above
            # (see the comment there for why its position moved twice); this is
            # the instrument, printed here beside the other join diagnostics.
            #
            # `benchmark_*` is the second half `#563` added: `repriced` counts
            # sides whose PRICE moved to a venue, `benchmark_rows` counts rows
            # whose FAIR VALUE moved with it. The two being different numbers is
            # the whole finding -- the first was non-zero and the second did not
            # exist, which is how a live price came to be scored against a
            # pregame benchmark.
            try:
                grid_reprice = enrichment.get("venue_reprice")
                if isinstance(grid_reprice, Mapping):
                    print(
                        f"[layer2_shortlist] GRID_REPRICE sport={sport}"
                        f" sides_seen={grid_reprice.get('sides_seen')}"
                        f" repriced={grid_reprice.get('repriced')}"
                        f" by_source={grid_reprice.get('by_source')}"
                        f" benchmark_rows={grid_reprice.get('benchmark_rows')}"
                        f" benchmark_skipped={grid_reprice.get('benchmark_skipped')}"
                        f" error={grid_reprice.get('error')}",
                        flush=True,
                    )
            except Exception:
                pass

            # AND THE LIVE GAME-LINE JOIN, which has never printed anything.
            #
            # `attach_live_gamelines` returns a full coverage payload -- index
            # size, rows projected, priceable, and the per-reason withhold split
            # -- and every field of it went into the shortlist artifact and
            # nowhere else. That is the same computed-but-unprinted gap as the
            # seven drop counters and the three joins above it, and it is why
            # "the live moneyline join produced nothing" and "it produced
            # something the board then dropped" looked identical from the logs.
            try:
                gl_stats = enrichment.get("live_gamelines")
                if isinstance(gl_stats, Mapping) and gl_stats.get("supported") is not False:
                    print(
                        f"[layer2_shortlist] LIVE_GAMELINE_JOIN sport={sport} "
                        f"index={gl_stats.get('index_size')} "
                        f"considered={gl_stats.get('rows_live_gameline_considered')} "
                        f"projected={gl_stats.get('rows_live_gameline_projected')} "
                        f"priceable={gl_stats.get('rows_live_gameline_priceable')} "
                        f"withheld={gl_stats.get('rows_live_gameline_withheld')} "
                        # Display-only live numbers on rows it would not price (`#762`); 0 means none.
                        f"display={gl_stats.get('rows_live_display') or 0} "
                        # The `#762` lane-age gate: its switch, the oldest live lane this build judged (s; None = no
                        # lane time), and in shadow what it would refuse (rows / of those priced), by reason.
                        f"lane_age_gate={gl_stats.get('lane_age_gate')} "
                        f"lane_age_max={gl_stats.get('lane_age_max_s')} "
                        f"lane_age_would_refuse={gl_stats.get('lane_age_would_refuse')} "
                        f"lane_age_would_refuse_priced={gl_stats.get('lane_age_would_refuse_priced')} "
                        f"why={gl_stats.get('withheld_by_reason')} "                        # WHY AN EMPTY INDEX IS EMPTY. `index=0` reads as "no
                        # producer wired" and that reading was WRONG for WNBA on
                        # 2026-08-25: the lens builds every 60s and its lane was
                        # stamped `pregame`, which this join correctly refuses.
                        # `sources_seen` is the discriminator.
                        f"index_why={gl_stats.get('index_diagnostics')} "
                        f"reason={gl_stats.get('reason')} "
                        f"error={gl_stats.get('error')}",
                        flush=True,
                    )
            except Exception:
                pass

            # THE PRE-PUBLICATION POPULATION (`opportunity_population_ledger`, lane
            # `accuracy-assessment-0914`, user decision "Build it for all sports").
            # Every candidate this sport's build priced, recorded once per side per
            # day BEFORE `select_shortlist` cuts anything, so buckets can be graded
            # without the publication filter. Per sport, here, so the candidate list
            # is never held across sports. Default OFF; a failure to build the sink
            # leaves the board exactly as it was.
            _population_sink = None
            try:
                from syndicate.features.shared.opportunity_population_ledger import (
                    population_ledger_enabled,
                    record_population,
                )

                if population_ledger_enabled():
                    def _population_sink(candidates, _sport=sport):
                        record_population(candidates, sport=_sport, date=str(selected_date or ""))
            except Exception:
                _population_sink = None
            # ASK THE CALLEE, the file's standing rule for a kwarg the other
            # blob may not have yet (`c324447d` blanked the board once for want
            # of it). An older `layer2_board.py` simply runs without the index.
            try:
                import inspect as _inspect

                _rows_take_by_line = "openings_by_line" in _inspect.signature(build_layer2_rows).parameters
            except (TypeError, ValueError):
                _rows_take_by_line = False
            result = build_layer2_rows(
                grid,
                openings=openings_index,
                population_sink=_population_sink,
                **({"openings_by_line": openings_by_line} if _rows_take_by_line else {}),
            )
            sport_opportunities = list(result.get("opportunities") or [])
            # `sport` is carried on the grid row already, but stamp defensively:
            # select_shortlist buckets per sport and a missing slug would
            # collapse every sport into one bucket.
            for row in sport_opportunities:
                if not str(row.get("sport") or "").strip():
                    row["sport"] = sport
            opportunities.extend(sport_opportunities)
            # BOTH numbers, because either alone is ambiguous. `last_seen_keys`
            # is what this service could READ (0 => the `.state.json` sidecar
            # never crossed to this disk, or predates the 3-element format);
            # `cells_with_seen_age` is what actually JOINED (>0 keys but 0 cells
            # => the sidecar is here and the key shapes disagree). Reporting one
            # without the other cannot tell a delivery gap from a join gap.
            # Counted defensively: an instrument that can raise is worse than no
            # instrument, and this one walks a nested shape it does not own.
            cells_with_seen_age = 0
            try:
                for grid_row in grid:
                    if not isinstance(grid_row, Mapping):
                        continue
                    for by_side in (grid_row.get("cells") or {}).values():
                        if not isinstance(by_side, Mapping):
                            continue
                        for cell in by_side.values():
                            if isinstance(cell, Mapping) and cell.get("seen_age_seconds") is not None:
                                cells_with_seen_age += 1
            except Exception:
                cells_with_seen_age = -1  # walked and failed, distinct from a real 0
            per_sport_stats[sport] = {
                "quote_rows": len(quote_rows),
                "window_dates": list(window_dates),
                "dates_with_rows": list(dates_with_rows),
                # Stated even when rows DID come back: a window that lost 3 of 7
                # dates to unreadable shards still serves a board, and silently
                # serving a partial one is the failure mode this whole block
                # exists to prevent.
                **(
                    {
                        "error": (
                            f"quote read failed for {len(read_errors)} of "
                            f"{len(window_dates)} window dates: "
                            + "; ".join(f"{d} -> {e}" for d, e in sorted(read_errors.items()))
                        ),
                        "read_errors": dict(read_errors),
                    }
                    if read_errors
                    else {}
                ),
                "grid_rows": int(result.get("rows_in") or 0),
                # Stated on BOTH branches on purpose: a consumer that has to
                # infer "swept" from the absence of a key cannot tell it from a
                # payload written before this field existed.
                "sweep_state": "swept",
                "scheduled_games": int(
                    ((enrichment.get("game_state") or {}) if isinstance(enrichment.get("game_state"), dict) else {}).get("chips")
                    or 0
                ),
                "last_seen_keys": len(last_seen),
                "cells_with_seen_age": cells_with_seen_age,
                **({"last_seen_error": last_seen_error} if last_seen_error else {}),
                # Visible on purpose: "rows_with_projection: 0" is the signal that
                # #263 has regressed, and it is invisible from a row count.
                "enrichment": enrichment,
                "rows_with_model_edge": sum(
                    1 for row in sport_opportunities if row.get("model_edge_pct") is not None
                ),
                "sides_priced": int(result.get("sides_priced") or 0),
                "candidates": int(result.get("candidates") or 0),
                "scored": int(result.get("scored") or 0),
                "opportunities": len(sport_opportunities),
                "by_lane": result.get("by_lane") or {},
                # `#782`: why the gate put rows in `dead`, "<market_state>:<first reason>". This dict is an explicit
                # key list (see `#444` below), so a producer key reaches nobody until it is named here.
                "dead_by_reason": result.get("dead_by_reason") or {},
                # `#444`. BOTH halves of the bettable-book restriction, for the
                # reason every other rejection counter in this pipeline is
                # reported: a rule that trims silently cannot be told apart
                # from a thin slate.
                #
                # ADDED AFTER THE FILTER SHIPPED, which is the whole lesson.
                # `build_layer2_rows` returned these from the same commit that
                # introduced the rule -- and they still reached nobody, because
                # THIS dict is an explicit key list and a new key on the
                # producer does not appear in it. Measured on the served
                # payload 2026-08-16 18:52:57Z: the filter was demonstrably
                # working (best-book-outside-the-list 27 -> 0) and both of its
                # counters read `None` at every level of the payload. The
                # filter worked and was invisible.
                #
                # `#397`'s discipline says add the counter in the same commit
                # as the rule. It is not enough: the counter has to be added
                # everywhere the payload is ASSEMBLED, and on this path that is
                # three places, not one.
                "no_bettable_book": int(result.get("no_bettable_book") or 0),
                "repriced_to_bettable": int(result.get("repriced_to_bettable") or 0),
                # Lane `layer2-stale-book-pick` (2026-10-06): sides where a stale
                # book would have won the bettable pick and a fresh one was taken.
                # Computed by `build_layer2_rows`; forwarded here or it reaches nobody.
                "stale_book_skipped": int(result.get("stale_book_skipped") or 0),
            }
        except Exception as exc:
            per_sport_stats[sport] = {"error": f"{type(exc).__name__}: {exc}"}
            continue

    # SIGNAL-SCORE STAGE COUNTS (`signal_score_counts`, lane `signal-scoring`, 2026-12-26). One count per build, after
    # every sport's sink has recorded, so the file reflects this build's population. DEFAULT OFF
    # (`SYNDICATE_SIGNAL_SCORE_WRITE`), throttled to one count a minute, records only, never raises.
    try:
        from syndicate.features.shared import signal_score_counts as _ssc

        if _ssc.write_enabled():
            _ssc_out = _ssc.refresh_counts(str(selected_date or ""), throttle=True)
            if _ssc_out.get("status") not in ("off", "throttled"):
                print("[signal_score] COUNTS " + json.dumps(_ssc_out, sort_keys=True, default=str), flush=True)
    except Exception:
        pass

    # Selection policy is layer2_board's, not re-specified here: 100 per sport,
    # floor 30 per kind, remainder on merit, unused floor flowing to the other
    # kind. That floor is load-bearing -- without it MLB's 1,221 prop rows would
    # plausibly take all 100 slots from its 229 game rows, and a hard 50/50
    # would drop a better prop to seat a worse game line.
    #
    # `horizon_days` is the ONE knob passed through: the default (1 = today and
    # tomorrow) scopes the shortlist, and None gives the Forward view over the
    # same rows. Sentinel rather than None-as-default, because None is a
    # MEANINGFUL value here and a plain `horizon_days=None` default would make
    # the Forward view unreachable while looking like it was the default.
    # RE-PRICE FROM THE VENUES BEFORE THE GATES RUN.
    #
    # MEASURED 2026-08-24 23:23Z, once the drop counters were made visible:
    #
    #   LAYER2_SHORTLIST rows=0 considered=8600
    #     beyond_horizon=2416 beyond_quote_age=6184 stale_kickoff=0
    #
    # 71.9% of the board died on `beyond_quote_age` -- a 14h ceiling
    # (`SHORTLIST_MAX_QUOTE_AGE_SECONDS`) against OddsAPI quotes that were 13.9h
    # old. The board was not broken and the model was not starved; the prices
    # were simply too old to act on, and every sport but soccer has a tighter
    # ceiling than soccer's 24h.
    #
    # Kalshi and Polymarket US both publish their own `fetched_at` and both
    # refresh on minutes, not hours (Polymarket measured `slate_age_s=857`
    # against a 900s cadence). So a row priced from a venue is MINUTES old and
    # clears both ceilings ON MERIT -- which is the difference between fixing
    # the freshness and widening a gate to admit stale prices onto games that
    # have already started.
    #
    # ONLY ROWS ACTUALLY PRICED FROM A VENUE ARE RESTAMPED. `apply_venue_quotes`
    # returns everything else untouched, still carrying its real age, so this
    # cannot launder staleness through the gate built to catch it.
    try:
        from syndicate.features.shared.venue_quote_fanin import apply_venue_quotes

        repriced = apply_venue_quotes(opportunities, str(selected_date or ""))
        opportunities = list(repriced.get("rows") or opportunities)
        print(
            f"[layer2_shortlist] VENUE_REPRICE rows_in={repriced.get('rows_in')} "
            f"stamped={repriced.get('stamped')} unstamped={repriced.get('unstamped')} "
            # `unstamped` is the number that predicts whether this helped: those
            # rows keep whatever age they had and will still be gated on it.
            f"sports={repriced.get('sports')} "
            f"ceiling_s={repriced.get('ceiling_seconds_by_sport')} "
            f"by_source={repriced.get('by_source')} "
            f"selected_by_source={repriced.get('selected_by_source')}",
            flush=True,
        )
        # SEPARATE LINE, because it answers a different question and is the one
        # worth reading when `stamped` is low. `selected_by_source` says who
        # WON; this says whether the two sides of the join are even the same
        # shape. Measured 2026-08-25T00:02Z, polymarket_us offered 3,106 quotes
        # and won none of 237 -- which freshness cannot explain, since Kalshi
        # quotes no game lines at all.
        # WHICH SPORT PRODUCED WHAT, on the line that reports the board.
        #
        # MEASURED 2026-08-25: three consecutive builds logged
        # `VENUE_REPRICE rows_in=4296 sports=['nfl','soccer']` -- byte-identical
        # -- while MLB independently generated 411 candidates (44 game, 367
        # prop) and logged `GAME_CANDIDATES_EXIT sport=mlb rows=68`. MLB is
        # KEPT by the manifest gate and IS iterated here, so it was reaching
        # this loop and yielding zero opportunities, and nothing said so.
        #
        # `per_sport_stats` has carried `candidates`/`scored`/`sides_priced`/
        # `opportunities` per sport the entire time and was stored on the
        # result where only an artifact reader could see it. This is the same
        # computed-but-unprinted gap as the seven drop counters on
        # LAYER2_SHORTLIST: the number that identifies the sport at fault
        # existed and never reached a log line.
        print(
            "[layer2_shortlist] PER_SPORT_INGEST "
            + " ".join(
                f"{name}(cand={stat.get('candidates')},scored={stat.get('scored')},"
                f"priced={stat.get('sides_priced')},opps={stat.get('opportunities')},"
                f"lanes={stat.get('by_lane')})"
                for name, stat in sorted((per_sport_stats or {}).items())
            ),
            flush=True,
        )
        # THE ENRICHMENT STEP THAT DECIDES THE LANE.
        #
        # MEASURED 2026-08-25T02:59:03Z:
        #   mlb  cand=1302 scored=1300 priced=1390 opps=0
        #   wnba cand=1225 scored=1225 priced=1247 opps=0
        #   nfl  cand=2642 ... opps=112     soccer cand=9041 ... opps=4184
        #
        # Everything prices and scores, then MLB and WNBA emit nothing. The
        # filter is `board_lane == LANE_OPPORTUNITY`, and `opportunity_gate`
        # demotes to LANE_WATCHLIST when demotion is enabled AND the row has no
        # game state AND kickoff has passed. Only the two LIVE sports meet all
        # three -- nfl (08-28) and soccer have not kicked off, which is exactly
        # why they are unaffected.
        #
        # So the question is why `attach_game_state` matches zero MLB/WNBA rows
        # (`game_candidate_inputs` shows game_state="" is_live=false). That
        # join already RETURNS `chips`/`rows_matched`/`unmatched_teams` for this
        # purpose -- the 2026-08-06 soccer gap sat at 0 matched through nine
        # hypotheses for want of exactly this sample -- and it was being stored
        # where only an artifact reader could see it.
        #
        # The demotion itself is CORRECT and is not being touched: a started
        # game with unknown state may already be settled, and Polymarket is
        # armed with real money. The fix belongs upstream, in the join.
        for name, stat in sorted((per_sport_stats or {}).items()):
            step = ((stat or {}).get("enrichment") or {}).get("game_state")
            if isinstance(step, dict):
                print(
                    f"[layer2_shortlist] GAME_STATE_JOIN sport={name}"
                    f" chips={step.get('chips')} rows_matched={step.get('rows_matched')}"
                    f" unmatched={str(step.get('unmatched_teams'))[:200]}"
                    f" reason={step.get('reason')} error={step.get('error')}",
                    flush=True,
                )
            # THE STEP THAT CORRECTS A FROZEN CHIP, AND THE ONLY ONE THAT NEVER
            # PRINTED. `#413` records the mechanism: the chip reader uses
            # PRESENCE where freshness was meant, so whenever a game's feed was
            # first captured becomes its state for the rest of the day -- MIL@SD
            # read `live / TOP 9` off a FIVE-MINUTE-OLD artifact while the lens
            # read `Final`. `attach_live_game_state_from_lens` is the overlay
            # that fixes it, and its coverage payload went to the artifact and
            # nowhere else.
            #
            # MEASURED 2026-08-25 04:21:24Z, which is why this is here:
            # `basketball_momentum` reported wnba `post=2 live_events=0` on every
            # tick from 04:18:50Z, and the same build counted 184 wnba rows past
            # `attach_live_gamelines`' live-state check. Both games final, 184
            # rows live. `game.state` gates BOTH live guards --
            # `opportunity_gate`'s 900s clock and `live_edge_policy`'s refusal of
            # a settled market -- so a chip frozen at `live` means that refusal
            # never fires.
            #
            # `supported` is the field that matters: `_LIVE_GAME_STATE_SPORTS` is
            # `{mlb, soccer, ncaaf}` (ncaaf joined 2026-09-10 in `42d49364`), so
            # this returns `supported: False` for wnba and nfl -- for wnba it
            # always has. That is a stated refusal nobody could read.
            live_step = ((stat or {}).get("enrichment") or {}).get("live_game_state")
            if isinstance(live_step, dict):
                print(
                    f"[layer2_shortlist] LIVE_GAME_STATE_JOIN sport={name}"
                    f" supported={live_step.get('supported')}"
                    f" corrected={live_step.get('rows_corrected')}"
                    f" transitions={live_step.get('transitions')}"
                    f" snapshot_age_s={live_step.get('snapshot_age_seconds')}"
                    f" reason={live_step.get('reason')} error={live_step.get('error')}",
                    flush=True,
                )
        print(
            "[layer2_shortlist] VENUE_REPRICE_KEYS "
            f"unmatched_by_sport={repriced.get('unmatched_by_sport')} "
            f"board_wanted={repriced.get('unmatched_sample')} "
            f"board_wanted_by_sport={repriced.get('unmatched_sample_by_sport')} "
            f"selected_by_sport={repriced.get('selected_by_source_by_sport')} "
            f"offered_overlap={repriced.get('offered_overlap_by_sport')} "
            f"sources_offered={repriced.get('offered_sample')}",
            flush=True,
        )
    except Exception as exc:  # noqa: BLE001 -- never fatal to the build
        # A venue feed being unreachable must cost the reprice, not the board.
        print(f"[layer2_shortlist] VENUE_REPRICE_FAILED {type(exc).__name__}: {exc}", flush=True)

    try:
        # News again, right before selection (lane news-availability-gate, 2026-10-25): the build read it in its NHL
        # slot minutes ago, and a scratch posted since must not be seated by THIS build (10-23: 7:41 PM COL scratch,
        # read at 7:40:25, missed the 7:46 PM shortlist and its portfolio_commit).
        from syndicate.features.shared import news_availability

        restamped = news_availability.restamp_out_players(opportunities)
        if restamped:
            print(f"[layer2_shortlist] NEWS_RESTAMP_AT_SELECT {restamped}", flush=True)
    except Exception as exc:  # noqa: BLE001 -- the earlier stamp still stands; never fatal to the build
        print(f"[layer2_shortlist] NEWS_RESTAMP_FAILED {type(exc).__name__}: {exc}", flush=True)

    try:
        # The board's own date anchors the horizon (lane `layer2-next-day-horizon`): a next-day board built before 7 PM CT
        # otherwise drops every game of that day starting after 7 PM CT. See `select_shortlist`.
        anchor = _date_start_central(selected_date)
        # Default-off (props census 2026-12-06): see `layer2_order_candidates`.
        from syndicate.features.shared import layer2_order_candidates

        collect = layer2_order_candidates.enabled()
        extra = {"collect_order_candidates": True} if collect else {}
        if horizon_days is _UNSET:
            shortlist = select_shortlist(opportunities, horizon_anchor=anchor, **extra)
        else:
            shortlist = select_shortlist(opportunities, horizon_days=horizon_days, horizon_anchor=anchor, **extra)
        if collect:
            # POPPED, so the rows never reach the keyvalue board; only the small summary rides along.
            shortlist["order_candidates"] = layer2_order_candidates.write_order_candidates(
                shortlist.pop("order_candidates", None) or [], str(selected_date)
            )
    except Exception as exc:
        return {
            "rows": [],
            "error": f"select_shortlist failed: {type(exc).__name__}: {exc}",
            "per_sport_ingest": per_sport_stats,
        }

    # `per_sport_ingest`, NOT `per_sport`: select_shortlist already returns a
    # per_sport report (what was SELECTED per sport) and overwriting it would
    # silently destroy the selection accounting. These stats are the other half
    # -- what came IN per sport -- and the two together are what makes a sport
    # showing zero rows attributable to its slate rather than to a broken read.
    shortlist["per_sport_ingest"] = per_sport_stats
    shortlist["opportunities_considered"] = len(opportunities)

    # `#569`. Measured on the SELECTED rows, not on `opportunities`: the served
    # board is what a user calls stale, and the quote-age gate has already
    # dropped rows past `max_quote_age_seconds` by here -- so this reports the
    # ages that SURVIVED, which is the number the board actually shows.
    # `market_gone` ROWS ARE DROPPED HERE, BEFORE the diagnostics run, so the
    # STALE_ROW_CAUSE line reports what SURVIVED and the drop count is emitted
    # separately. A drop that made its own population invisible would be the
    # exact failure `_report_stale_row_causes` was fixed to stop.
    shortlist["rows"] = _drop_market_gone_rows(shortlist.get("rows"), selected_date, shortlist)

    _report_served_quote_ages(shortlist.get("rows"))
    _report_stale_row_causes(shortlist.get("rows"), selected_date)

    # BOARD CARDS ARE BUILT HERE, ON THE WORKER, AND PERSISTED.
    #
    # They were briefly translated at serve time instead, inside
    # `_hydrate_board_response_payload`. That was wrong twice over: it put a
    # per-request transformation over every shortlist row into the web service,
    # which reads artifacts and does not compute; and it meant the artifact was
    # not what the board actually showed, which defeats the reason L2-A is
    # worker-side at all -- settlement needs a record of what was RECOMMENDED,
    # and a card derived per request is not recorded anywhere.
    #
    # Web now reads `cards` and slices them by sport. A slice is a read-time
    # narrowing of persisted data, which is what
    # slice_intelligence_board_state_for_request already does; a field mapping
    # is not.
    # MOVEMENT IS JOINED FROM THE OPENING LEDGER, AND THE LOAD HAPPENS HERE --
    # ONCE PER BUILD, OUTSIDE THE PER-ROW LOOP.
    #
    # That placement IS the fix for `#372`. The previous movement
    # implementation called `load_odds_history_payload_for_sport` inside the
    # per-row card builder; the MLB shard is ~20MB and `#370` made a miss load a
    # second one, which stalled the whole shortlist build -- 70 minutes of no
    # `LAYER2_SHORTLIST` line, no exception, no failure log. The disabled
    # function's own docstring named the remedy: use the place that already
    # holds the data.
    #
    # `load_openings` reads one small JSONL of the rows THIS BOARD published
    # today (~100/sport), which `record_openings` writes a few lines below. So
    # the read is of our own output, not of the full quote history, and
    # `_movement_from_opening` does no IO at all.
    #
    # Read BEFORE `record_openings` runs, deliberately: that call appends
    # today's rows, and movement must compare against the FIRST time we
    # published a row, not against the copy we are writing this instant.
    # THE CALLER MUST TOLERATE AN OLDER CALLEE, AND THIS COST A PRODUCTION
    # INCIDENT TO LEARN (2026-08-16 20:34Z).
    #
    # These two files deploy as separate blobs onto a long-lived worker, so
    # there is no instant at which they are guaranteed to be the same vintage.
    # Deploy `c324447d` shipped THIS file carrying `openings=` while
    # `layer2_board.py` on the worker still had the one-argument signature:
    # `TypeError: unexpected keyword argument 'openings'` -> caught by the
    # `except` below -> `cards = []` -> and because `layer2_is_primary` is True
    # with `legacy_candidate_count` 0, **a blank board**, announced only by a
    # `cards_error` string nobody reads.
    #
    # The guard for that was a message to the deploying session. A message is
    # not a guard. So: ASK THE CALLEE WHAT IT ACCEPTS, then call it that way.
    # `inspect.signature` rather than `except TypeError`, because a bare
    # TypeError retry cannot tell "that parameter does not exist" from a real
    # TypeError raised INSIDE the function, and would silently drop movement on
    # a genuine bug.
    #
    # Degrading to a board WITHOUT movement is the correct failure: movement is
    # an enrichment, the rows are already correct, and a board that ranks
    # without a movement term is the board that shipped for months.
    cards_compat_note = None
    try:
        import inspect

        from syndicate.features.shared.layer2_board import layer2_rows_to_board_cards

        rows_for_cards = shortlist.get("rows") or []
        try:
            card_params = inspect.signature(layer2_rows_to_board_cards).parameters
        except (TypeError, ValueError):
            card_params = {}
        accepts = "openings" in card_params
        # `layer2-row-parity`: the price trail and row context ride the same
        # probe. An older `layer2_board.py` without them still builds cards, just
        # without sparklines, headshots and explainers.
        card_extras: dict[str, Any] = {}
        if "price_trail" in card_params:
            card_extras["price_trail"] = price_trail_index
        if "row_context" in card_params:
            card_extras["row_context"] = row_context
        if "openings_by_line" in card_params:
            card_extras["openings_by_line"] = openings_by_line
        if accepts:
            shortlist["cards"] = layer2_rows_to_board_cards(rows_for_cards, openings=openings_index, **card_extras)
        else:
            # Older `layer2_board.py` on this worker. Build the board it CAN
            # build rather than no board at all, and say so -- an unexplained
            # empty movement column is `#368`'s defect over again.
            shortlist["cards"] = layer2_rows_to_board_cards(rows_for_cards)
            cards_compat_note = (
                "layer2_board.layer2_rows_to_board_cards has no `openings` parameter on this "
                "deploy; cards built WITHOUT movement/steam. Ship layer2_board.py alongside "
                "pipeline/layer2_shortlist.py to restore it."
            )
    except Exception as exc:
        shortlist["cards"] = []
        shortlist["cards_error"] = f"{type(exc).__name__}: {exc}"
    if cards_compat_note:
        shortlist["cards_compat_note"] = cards_compat_note

    # `#565`. DID THE SOCCER CONTEXT MEMO ACTUALLY DEDUPE, AND AT WHAT COST?
    #
    # Printed at the end of the build so the counts describe a complete cycle,
    # and reset immediately after so each build's line stands alone.
    #
    # `hits` is the saving. `misses` is the floor -- the number of DISTINCT
    # league-weeks this build genuinely had to construct, which is the number
    # that matters if the build is still slow afterwards. A high miss count with
    # near-zero hits means the live vintage is churning every cycle and the
    # memo cannot help; that is a real possible outcome on a busy match evening
    # and it must be visible rather than inferred from the clock.
    try:
        from syndicate.features.soccer.cards import (
            reset_soccer_cards_context_cache_stats,
            soccer_cards_context_cache_stats,
        )

        _cc = soccer_cards_context_cache_stats()
        _cc_total = int(_cc.get("hits") or 0) + int(_cc.get("misses") or 0)
        print(
            f"[layer2_shortlist] SOCCER_CONTEXT_CACHE hits={_cc.get('hits')} "
            f"misses={_cc.get('misses')} calls={_cc_total} "
            f"seconds_saved={round(float(_cc.get('seconds_saved') or 0.0), 1)}",
            flush=True,
        )
        reset_soccer_cards_context_cache_stats()
    except Exception as _cc_exc:  # pragma: no cover - telemetry must never cost the board
        print(
            f"[layer2_shortlist] SOCCER_CONTEXT_CACHE_UNAVAILABLE "
            f"{type(_cc_exc).__name__}: {_cc_exc}",
            flush=True,
        )

    # `#541`. CAN EVERY CARD FIND ITS CHIP? Twice this defect has been found by
    # a person looking at the board -- MLS 2026-08-22, La Liga 2026-08-24 --
    # and both times every count on this line was healthy while some cards
    # printed full club names because they resolved no chip. The join runs in
    # the BROWSER, so nothing server-side ever saw it. This is the reading that
    # makes it visible without a user noticing first.
    #
    # WHOLLY GUARDED. Coverage telemetry must never be able to cost the board:
    # a bad slate or a slow read has to leave the shortlist exactly as it found
    # it.
    #
    # `#563`: THE PUBLISH THAT USED TO LIVE HERE HAS MOVED to the top of this
    # function -- see the `_published_chips` block there for the measurement.
    # What remains is only the join question, which genuinely cannot run any
    # earlier because it needs `cards`. It now MEASURES THE CHIPS THAT WERE
    # ACTUALLY PUBLISHED rather than building a second set: `build_game_chips`
    # holds a 30-second TTL cache and this point is ~20 minutes downstream of
    # the publish, so a rebuild here would silently describe a DIFFERENT set of
    # chips from the ones web is serving -- and a coverage line that does not
    # describe the served artifact is worse than none.
    #
    # THE CONSEQUENCE, STATED: if the early build failed, this reports every
    # card as `no_chip_available` rather than retrying. That is the honest
    # reading -- web IS serving no chips for this cycle -- and the cause is named
    # on its own line (`GAME_CHIPS_BUILD_UNAVAILABLE`) so it is separable from a
    # join failure, which is the distinction this telemetry exists to draw.
    try:
        from syndicate.features.shared.chip_join_coverage import chip_join_coverage

        _cards = shortlist.get("cards") or []
        _chips = _published_chips
        if _chips or _cards:
            # Per-sport, because one sport's healthy window says nothing about
            # another's -- MLB reads 400/400 in the same breath as soccer's 222
            # misses, and a single total would let one hide the other.
            _chip_counts: dict[str, int] = {}
            _chip_dates: dict[str, list[str]] = {}
            for _chip in _chips or ():
                if not isinstance(_chip, Mapping):
                    continue
                _cs = str(_chip.get("sport") or "").strip().lower()
                _chip_counts[_cs] = _chip_counts.get(_cs, 0) + 1
                _start = str(_chip.get("start_time_utc") or "")[:10]
                if _start:
                    _seen = _chip_dates.setdefault(_cs, [])
                    if _start not in _seen:
                        _seen.append(_start)
            for _dates in _chip_dates.values():
                _dates.sort()
            _coverage = chip_join_coverage(_cards, _chips) if _cards else {"by_sport": {}}
            shortlist["chip_join_coverage"] = _coverage
            for _sport, _b in sorted((_coverage.get("by_sport") or {}).items()):
                print(
                    f"[layer2_shortlist] CHIP_JOIN_COVERAGE sport={_sport} "
                    # HOW MANY CHIPS EXISTED AT ALL, and over WHAT DATES.
                    # Without these, `no_chip_available=222` is uninterpretable:
                    # it reads identically for "the board's horizon runs past
                    # the chip window" (expected, cosmetic) and "the chip build
                    # returned almost nothing" (an outage). The first reading
                    # (2026-08-24 15:34:53Z) was exactly that ambiguous, which
                    # is how this line earned the extra two fields.
                    f"chips={_chip_counts.get(_sport, 0)} "
                    f"chip_dates={_chip_dates.get(_sport) or None} "
                    f"cards={_b.get('cards')} by_id={_b.get('by_id')} "
                    f"by_matchup={_b.get('by_matchup')} by_canonical={_b.get('by_canonical')} "
                    # THE TWO THAT MATTER, and they have different owners:
                    # `no_chip_available` is the chip window (the card WILL
                    # print its matchup verbatim), `needs_fallback` is the
                    # alias map (it is one spelling away from that).
                    f"needs_fallback={_b.get('needs_fallback')} "
                    f"no_chip_available={_b.get('no_chip_available')} "
                    # Should be 0 forever after the canonical keys shipped. A
                    # non-zero value means cards are reaching the board from a
                    # path that does not stamp them, which is a different bug
                    # from either of the two above.
                    f"unknown_no_key={_b.get('unknown_no_key')} "
                    # The SPELLINGS. Every fix here has been an alias entry,
                    # and an alias entry needs the exact string each feed used
                    # -- "Athletic Bilbao" vs "Athletic Club" was the entire
                    # finding, and no count could have said it.
                    f"samples={_b.get('samples')}",
                    flush=True,
                )
    except Exception as exc:  # pragma: no cover - telemetry must never break the board
        print(
            f"[layer2_shortlist] CHIP_JOIN_COVERAGE_UNAVAILABLE {type(exc).__name__}: {exc}",
            flush=True,
        )

    # Both numbers, so "no movement on the board" is attributable: 0 openings
    # loaded is a different fact from openings loaded and nothing having moved.
    # BOTH numbers, because either alone is unattributable -- the third time
    # this lesson has been paid for in this file. `openings_records` is what the
    # ledger HELD; `openings_loaded` is how many distinct bets that collapsed
    # to. Thin movement is then separable into "the ledger is sparse" (records
    # low) versus "the key does not join" (records high, matched low), which is
    # exactly the distinction I had to infer by hand at 21:02Z because neither
    # number was published.
    shortlist["openings_records"] = openings_records
    shortlist["openings_loaded"] = len(openings_index)
    # The join's own hit rate, computed over the rows actually published. A
    # coverage number that lives only in my head is how "movement is thin" went
    # three hours without a cause.
    try:
        # Imported HERE, not reused from the loader block above: those names are
        # bound inside a `try` that can fail, and a NameError raised while
        # computing an instrument would take the build down for the sake of a
        # counter.
        from syndicate.features.shared.layer2_board import movement_join_key as _movement_key

        published = shortlist.get("rows") or []
        # EVERY KEYABLE ROW IS ELIGIBLE (lane `layer2-row-parity`): movement no
        # longer excludes props, so neither does its coverage number.
        eligible = [r for r in published if _movement_key(r)]
        matched = sum(1 for r in eligible if _movement_key(r) in openings_index)
        shortlist["movement_eligible_rows"] = len(eligible)
        shortlist["movement_rows_matched"] = matched
    except Exception:
        # An instrument that can break the build is worse than no instrument.
        shortlist["movement_eligible_rows"] = -1
        shortlist["movement_rows_matched"] = -1
    if openings_error:
        shortlist["openings_error"] = openings_error

    # PER-SPORT HEALTH OF THE ROWS ACTUALLY PUBLISHED (`#505`).
    #
    # Every counter above describes a STAGE — the join, the ledger, the grid.
    # None of them describes THE BOARD, and three separate user reports on
    # 2026-08-22 were about the board: stale lines, blank projections, no
    # movement. Each was answerable only by eyeballing the served page, which
    # is the position `#296` exists to prevent.
    #
    # Counted over `shortlist["rows"]` — what a reader actually sees — and split
    # per sport, because soccer's answer and MLB's are different and a combined
    # number hides both.
    try:
        # Imported here for the same reason the movement helpers are: a
        # NameError raised while computing an instrument must not take the
        # build down.
        from syndicate.features.shared.layer2_board import (
            _row_quote_age_seconds as _row_quote_age,
        )

        published_rows = shortlist.get("rows") or []
        health: dict[str, dict[str, object]] = {}
        ages_by_sport: dict[str, list[float]] = {}
        for row in published_rows:
            slug = str(row.get("sport") or "?").strip().lower() or "?"
            bucket = health.setdefault(
                slug,
                {"rows": 0, "pregame_proj": 0, "live_proj": 0, "no_proj": 0, "edged": 0, "live_rows": 0},
            )
            bucket["rows"] = int(bucket["rows"]) + 1  # type: ignore[call-overload]
            projection = row.get("projection") if isinstance(row.get("projection"), Mapping) else None
            basis = str((projection or {}).get("basis") or "").strip()
            if not projection:
                bucket["no_proj"] = int(bucket["no_proj"]) + 1  # type: ignore[call-overload]
            elif basis == "live_resim":
                bucket["live_proj"] = int(bucket["live_proj"]) + 1  # type: ignore[call-overload]
            else:
                bucket["pregame_proj"] = int(bucket["pregame_proj"]) + 1  # type: ignore[call-overload]
            if (projection or {}).get("edge_vs_market_pct") is not None:
                bucket["edged"] = int(bucket["edged"]) + 1  # type: ignore[call-overload]
            # `age_seconds` IS NOT ON A PUBLISHED ROW. The first reading came
            # back `age_p50s=None` on all four sports, which read as "no ages"
            # and actually meant "wrong field". The grid row has
            # `age_seconds`; the BOARD row carries it under
            # `quote.book_age_seconds` / `quote.quote_seen_age_seconds`, and
            # `_row_quote_age_seconds` is the existing resolver that prefers
            # seen-age and falls back to book age. Reusing it rather than
            # reaching into `quote` here, so the staleness the board REPORTS
            # and the staleness its own max-age gate ENFORCES cannot diverge.
            age = _row_quote_age(row)
            if age is not None:
                ages_by_sport.setdefault(slug, []).append(float(age))
            # WHY `live_proj` IS ZERO — the counter alone cannot say whether no
            # live row reached the board or live rows reached it unprojected.
            # Measured 2026-08-22 20:1xZ: `live_proj=0` on ALL FOUR sports
            # including MLB, whose live re-sim demonstrably works, so the
            # distinction decides whether this is a projection failure or a
            # SELECTION one (a live row with no edge is dropped by the A3
            # filter before it is ever published).
            if str(row.get("market_state") or "").strip().lower() == "live":
                bucket["live_rows"] = int(bucket.get("live_rows") or 0) + 1  # type: ignore[call-overload]
        for slug, bucket in health.items():
            ages = sorted(ages_by_sport.get(slug) or [])
            if ages:
                # p50/p90/max rather than a mean: one dead line among fresh ones
                # barely moves a mean, and a dead line is exactly the complaint.
                bucket["age_p50_s"] = int(ages[len(ages) // 2])
                bucket["age_p90_s"] = int(ages[min(len(ages) - 1, int(len(ages) * 0.9))])
                bucket["age_max_s"] = int(ages[-1])
        for slug, bucket in sorted(health.items()):
            print(
                f"[layer2_shortlist] LAYER2_BOARD_HEALTH sport={slug} "
                f"rows={bucket.get('rows')} "
                f"pregame_proj={bucket.get('pregame_proj')} "
                f"live_proj={bucket.get('live_proj')} "
                f"no_proj={bucket.get('no_proj')} "
                f"live_rows={bucket.get('live_rows')} "
                f"edged={bucket.get('edged')} "
                f"age_p50s={bucket.get('age_p50_s')} "
                f"age_p90s={bucket.get('age_p90_s')} "
                f"age_maxs={bucket.get('age_max_s')} "
                # Cross-sport, stated as such so nobody reads them as this
                # sport's: they are computed once over the whole shortlist.
                f"all_openings_loaded={shortlist.get('openings_loaded')} "
                f"all_movement_eligible={shortlist.get('movement_eligible_rows')} "
                f"all_movement_matched={shortlist.get('movement_rows_matched')}",
                flush=True,
            )
        shortlist["board_health_by_sport"] = health
    except Exception:
        pass

    # RECORD THE OPENING PRICE OF EVERY ROW WE ARE ABOUT TO PUBLISH (audit §7 #1).
    #
    # The comment above says settlement needs a record of what was RECOMMENDED.
    # It does, and until now that record existed in exactly one place --
    # `evaluation_ledger_chunks/<date>.jsonl` -- which is unreadable in
    # practice. Measured 2026-08-14: its 2026-08-05 chunk is 367,229,260 bytes
    # and refresh-worker SKIPS it (`SKIP_OVERSIZED_LEDGER_CHUNK ...
    # ceiling=256000000`), and 19 of the 21 dates in the window do not exist at
    # all. Meanwhile the CLOSE for those same markets is recoverable for ~100%
    # of them from odds history. So the opening was the missing half, and every
    # build that published rows without recording them lost that day's CLV
    # permanently. Unrecorded is unrecoverable.
    #
    # HERE rather than in `intelligence_state`, because both the heavy path and
    # `_refresh_layer2_shortlist_only` reach the board through this function --
    # wiring the two call sites separately is how one of them silently stops
    # recording. First-sighting-only, so this appends the number of NEW markets
    # per day (kilobytes), not one row per tick.
    #
    # Never raises, per this function's contract: a board that already works
    # must not be taken down by instrumentation added beside it.
    try:
        shortlist["chips_live"] = _live_chip_count(_published_chips)
    except Exception:
        shortlist["chips_live"] = None
    try:
        from syndicate.features.shared.clv_opening_ledger import (
            opening_ledger_enabled,
            record_openings,
        )

        if opening_ledger_enabled():
            shortlist["clv_openings"] = record_openings(
                shortlist.get("rows") or [], date=str(selected_date or "")
            )
    except Exception as exc:
        shortlist["clv_openings_error"] = f"{type(exc).__name__}: {exc}"
    # `layer2-row-parity`: what the cards were drawn from, and this build's price
    # points, appended AFTER the cards read the trail as it stood -- the same
    # before/after order as the openings. Never raises into the shortlist.
    shortlist["price_trail_keys"] = len(price_trail_index) if price_trail_index is not None else None
    if price_trail_error:
        shortlist["price_trail_error"] = price_trail_error
    context_errors = row_context.get("errors") if isinstance(row_context, Mapping) else None
    shortlist["row_context"] = {
        "mlb_narratives": len(row_context.get("narratives") or {}) if isinstance(row_context, Mapping) else 0,
        "nfl_espn_ids": len(row_context.get("nfl_espn_ids") or {}) if isinstance(row_context, Mapping) else 0,
        "errors": dict(context_errors) if isinstance(context_errors, Mapping) else {},
    }
    try:
        from syndicate.features.shared.clv_price_trail import price_trail_enabled, record_price_trail

        if price_trail_enabled():
            shortlist["clv_price_trail"] = record_price_trail(
                shortlist.get("rows") or [], date=str(selected_date or ""), trail=price_trail_index
            )
    except Exception as exc:
        shortlist["clv_price_trail_error"] = f"{type(exc).__name__}: {exc}"
    return shortlist


# ---------------------------------------------------------------------------
# DEFINED AT THE END OF THE MODULE ON PURPOSE.
#
# `tests/test_shortlist_enrichment_parity.py::test_the_state_correction_runs_
# before_projections` pins `#413`'s ordering rule by finding the FIRST
# `attach_projections(` CALL in this file and requiring it to come after
# `attach_live_game_state_from_lens(`. `live_edge_policy` reads the state the
# correction writes, so stamping projections first would leave a settled game's
# edges standing.
#
# The enrichment tuple's order is unchanged and still correct -- but a helper
# defined ABOVE that tuple puts an `attach_projections(` call earlier in the
# source than the state correction, and the guard reads source order. It failed
# exactly that way when this helper sat above `build_layer2_shortlist`. Keeping
# the definition down here keeps the guard measuring what it means to measure
# instead of being weakened to accommodate a helper.
# ---------------------------------------------------------------------------
# Sports whose per-date projection join ALREADY reads the whole slate window
# internally, so looping it per date re-scans the same grid against
# near-identical indexes. See `_attach_projections_over_window`.
#
# NFL JOINS ARE DATE-BLIND, so they belong here too `[2026-10-06, lane
# layer2-coverage-identity-merge]`. `load_nfl_prop_projections` accepts
# `selected_date` "for signature" only and resolves the CURRENT season/week, and
# `load_nfl_game_projections` builds a season-wide index keyed by each row's own
# commence_time. Seven passes were seven identical joins over the whole grid.
# Measured on the fleet 2026-10-06 19:00Z: the shortlist's NFL `prop_coverage`
# read rows_considered 5131 and games_in_index 2247 (= 321 x 7), against a
# single-date book-grid's games_in_index 321.
_SELF_WINDOWING_PROJECTION_SPORTS = frozenset({"soccer", "nfl"})

# Coverage-half keys that name the ARTIFACT a join read rather than count rows
# it joined. Summing them across window dates is meaningless (season 2026 x 7 =
# 14182), so the window merge carries their distinct values instead.
#
# `games_in_index` / `games_in_artifact` are deliberately NOT here
# `[2026-10-07, lane layer2-coverage-games-in-sum]`. They were, for NFL's
# season-wide index, but NFL now joins once, and for the sports that still loop
# the index is DATE-KEYED, so the sum is the window's real game count. An A/B of
# the old and new merge over the fleet's real per-date coverage read NBA
# `games_in_index` 9 -> [3, 6] and NHL `games_in_artifact` 13 -> [10, 3] with
# them in this set.
_COVERAGE_IDENTITY_KEYS: frozenset[str] = frozenset()


def _is_coverage_identity_key(key: str) -> bool:
    return key.startswith("artifact_") or key in _COVERAGE_IDENTITY_KEYS


def _summarise_projection_half(half: Any) -> str:
    """The attribution a nested coverage half already carries, as one token.

    Only the keys that are PRESENT, so a producer that does not count a bucket
    reads as silent rather than as zero -- "absent" and "measured zero" are
    different claims and a log that conflates them is how a 76% miss went
    unattributed. Values are ints and short strings from the join's own
    counters; nothing is computed here.

    Returns `""` when there is nothing to say, and the caller omits the token
    entirely rather than printing an empty one.
    """
    if not isinstance(half, Mapping):
        return ""
    keys = (
        "rows_considered",
        "rows_with_projection",
        "unmatched_key_rows",
        "no_probability_rows",
        "no_line_rows",
        "unsupported_market_rows",
        "artifact_season",
        "artifact_week",
        "artifact_rows",
        "reason",
        "error",
    )
    parts = []
    for key in keys:
        if key not in half:
            continue
        value = half.get(key)
        if value is None:
            continue
        parts.append(f"{key}={value}")
    return "{" + ",".join(parts) + "}" if parts else ""


def _attach_projections_over_window(
    grid: list,
    *,
    sport: str,
    selected_date: str,
    window_dates: Iterable[str],
) -> dict[str, Any]:
    """`attach_projections` across every date the grid's rows came from.

    See the call site for why. Summing rather than replacing matters: a caller
    reading `rows_with_projection` off the last date alone would report a
    fraction of the window and look like a partial join.

    A per-date failure is recorded and skipped rather than raised -- the
    enrichment loop already treats an exception as fatal to the step, and
    losing six dates because one shard is unreadable is the failure mode
    `#379` fixed on the quote side.
    """
    from syndicate.features.shared.board_enrichment import attach_projections

    dates = [str(d)[:10] for d in (window_dates or []) if str(d or "").strip()]
    if selected_date and selected_date[:10] not in dates:
        dates.insert(0, selected_date[:10])
    if not dates:
        dates = [selected_date]

    # THE ROWS' OWN KICKOFF DATES, not only the slate window `[2026-10-02, lane
    # layer2-freshness-1h]`. A single-date sport's window is `[selected_date]`,
    # but its grid still carries tomorrow's games once the books post them.
    # Measured on the fleet board 2026-10-02 14:47Z: every unprojected NHL game
    # row was a 10-03 game, every 10-02 one was projected, and
    # `predictions_2026-10-03.csv` was already on disk -- the index for 10-03 was
    # simply never built. CENTRAL date, because slate files are named that way;
    # a 7pm CT puck drop is the next UTC day (`central_date_from_iso`). Bounded
    # to `_ROW_DATE_HORIZON_DAYS` past the slate so one malformed commence_time
    # cannot fan this out into a scan of unrelated files. Soccer's own join
    # already spans its window, so it is excluded for the reason given below.
    if sport not in _SELF_WINDOWING_PROJECTION_SPORTS:
        dates.extend(d for d in _row_kickoff_dates(grid, selected_date) if d not in dates)

    # A SPORT WHOSE OWN JOIN ALREADY SPANS THE WINDOW MUST BE JOINED ONCE.
    #
    # The guard above this call site says: "LAST DATE WINS ON A COLLISION, which
    # cannot occur in practice: a row belongs to exactly one kickoff date, so two
    # dates' indexes never claim the same row." The premise is about ROWS and it
    # is true. The conclusion is about INDEXES and it is false for soccer.
    #
    # `board_enrichment` resolves `resolve_window_dates("soccer", d, window="slate")`
    # -- seven days -- and passes it to `load_soccer_projections` INSIDE each
    # call (board_enrichment.py:1113). So the pass for D1 builds an index over
    # D1..D1+6 and the pass for D2 builds one over D2..D2+6, and those two
    # indexes claim overwhelmingly the SAME rows. Seven passes, seven near-identical
    # indexes, one grid.
    #
    # The attach itself is idempotent -- it overwrites `row["projection"]` -- so
    # nothing is corrupted. What breaks is every COUNT, because the counts are
    # summed across passes: `rows_considered` becomes 7x the grid, and
    # `rows_with_projection` counts a single row up to seven times and can
    # exceed the true row count. The rate survives roughly (both terms inflate),
    # the absolute numbers do not, and `unmatched_match_rows` inflates worst
    # because a pass whose index misses a fixture contributes every one of that
    # fixture's rows again.
    #
    # MEASURED 2026-09-03, same day, soccer:
    #     windowed telemetry   pct_projected 26.0%   unmatched_match 56.4%
    #     single pass          pct_projected 49.3%   unmatched_match 10.0%
    #
    # EXPLICIT SET, NOT A HEURISTIC. Whether a join self-widens is a fact about
    # that join's code, not something to infer from the sport's window length --
    # ncaaf also spans days and its joins filter by `selected_date`, so it
    # genuinely needs this loop. (NFL was listed beside it until 2026-10-06; its
    # joins turned out never to read the date -- see the constant.) Adding a sport here without widening its
    # join would silently narrow its coverage to one date, which is `#379`'s
    # defect running backwards.
    if sport in _SELF_WINDOWING_PROJECTION_SPORTS and len(dates) > 1:
        dates = [selected_date[:10] if selected_date else dates[0]]

    merged: dict[str, Any] = {}
    per_date: dict[str, Any] = {}
    errors: dict[str, str] = {}
    # Coverage-half identity values seen per (half, key), and the rate keys each
    # half carried -- both resolved after the loop.
    identities: dict[tuple[str, str], list[Any]] = {}
    half_rates: dict[str, set[str]] = {}
    # EVERY per-date COUNT belongs here. A counter merged by the `elif` below is
    # merged by "first non-falsy wins", which reports ONE PASS rather than the
    # window -- and for a dict it is worse: `{}` equals none of
    # `(None, 0, False, "")`, so an empty first pass STICKS PERMANENTLY and the
    # field can never be overwritten. Measured 2026-09-03: `unprojected_by_market`
    # was added outside this tuple and read `{}` on a window that had values,
    # while `player_alias_hits` read one pass's 1,211. Same defect the merged
    # `reason` has, found the same day.
    summable = (
        "rows_considered",
        "rows_with_projection",
        # The numerator of `pct_with_edge`. It was NOT here while that rate was
        # being merged by "first non-falsy wins", so a window served one pass's
        # edge count next to a summed denominator.
        "rows_with_edge",
        "rows_with_true_probability",
        "unprojected_no_field",
        "player_alias_hits",
        "player_alias_ambiguous",
        "unmatched_player_rows",
        "unsupported_market_rows",
        # LEFT OUT OF THE FIRST PASS AT THIS LIST, and the omission is the
        # candidate for an 80,655-row hole. Measured 2026-09-03 18:09:22Z, after
        # the other buckets began summing: projected + the summed misses came to
        # 62,586 of considered 143,241, leaving 56.3% unaccounted -- while a
        # static audit of the row loop found SIX exits and SIX counters, i.e. no
        # uncounted exit at all. The only counter still merged by
        # "first non-falsy wins" was this one, reading 106 where a summed value
        # should be four figures. Adding a bucket to the sum is not evidence it
        # is the hole; the next reading is.
        "unmatched_match_rows",
        # MLB props' cause split. Same rule as everything above: a count that is
        # not here reports one pass and reads as the window.
        "player_rows_considered",
        "player_unmatched_name",
        "player_no_projection",
        "game_rows_considered",
        "game_no_projection",
        # THE NUMERATOR WHOSE DENOMINATOR WAS ALREADY HERE `[2026-09-29, lane
        # layer2-window-merge-counters]`. `game_rows_considered` summed while
        # `game_rows_with_projection` fell to "first non-falsy wins", so NCAAF
        # served **41 / 644** -- 41 frozen at 2026-10-02 (where it was 41/41,
        # 100%) against a denominator summed over seven dates whose 10-03 slice
        # alone holds 536 game rows. Numerator and denominator from two different
        # populations: the exact defect the comments above this tuple were written
        # about, reappearing one key later.
        "game_rows_with_projection",
        # The prop half of the same split. Measured the same day: NCAAF's "props
        # are healthy, 44/49" was 44 and 49 frozen on DIFFERENT dates and divided
        # by each other -- not a rate at all.
        "prop_rows_considered",
        "prop_rows_with_projection",
        # NHL's prop population (lane `nhl-prop-counter-honesty`, same day) rides
        # this list too, or its 0-of-N freezes at the first date and reports one
        # slate as the window.
        "rows_unsupported_game_market",
        # Slate-shape counters. Frozen at the first date, these described a single
        # Tuesday (4 indexed, 3 unratable) while sitting beside a 644-row window.
        "games_indexed",
        "games_unratable_opponent",
    )
    # Per-key SUM, because a dict cannot go through `summable` above.
    summable_dicts = ("unprojected_by_market",)
    # The nested coverage halves need their OWN rule, not `summable_dicts`, for
    # two reasons that each corrupt the payload silently:
    #
    # 1. `isinstance(False, int)` is True in Python, so a numeric sum turns
    #    `supported: False` into `supported: 0` and `supported: True` into a TALLY
    #    OF DATES. A capability is not a count.
    # 2. `reason` is a string, so `summable_dicts` would DROP it, while the
    #    current "first non-falsy wins" keeps ONE date's reason and serves it as
    #    the window's -- which is how `game_coverage.reason` came to read "no
    #    NCAAF SmartSim2 projections for this date" across a seven-date window
    #    that projects hundreds of rows. Same defect `#633` fixed at the TOP
    #    level; the nested halves were never covered by it.
    coverage_halves = ("game_coverage", "prop_coverage")
    # RATES ARE NOT COUNTS AND MUST NOT BE MERGED AT ALL -- they have to be
    # RE-DERIVED from the merged counts after the loop.
    #
    # A rate falls to the `elif` below, which is "first non-falsy wins", so a
    # window has been reporting the FIRST date's `pct_projected` beside a summed
    # `rows_considered` and a summed `rows_with_projection` -- three numbers from
    # two different populations, in one dict, where the rate is the one a reader
    # quotes. Summing them instead would be worse (percentages do not add).
    #
    # Explicit table rather than a `pct_` prefix rule: the numerator and the
    # denominator are the whole content of a rate, and guessing them from a name
    # is how `pct_player_name_missed` would have been divided by `player_rows` --
    # a legacy alias for EVERY row, game markets included.
    derived_rates = {
        "pct_projected": ("rows_with_projection", "rows_considered"),
        "pct_with_edge": ("rows_with_edge", "rows_considered"),
        "pct_player_name_missed": ("player_unmatched_name", "player_rows_considered"),
    }

    for date_key in dates:
        try:
            coverage = attach_projections(grid, sport=sport, selected_date=date_key)
        except Exception as exc:  # noqa: BLE001 - one bad date must not lose the rest
            errors[date_key] = f"{type(exc).__name__}: {exc}"
            continue
        if not isinstance(coverage, Mapping):
            continue
        # The per-date REASON is kept alongside the counts, not just the
        # counts: "which dates were empty and why" is the whole diagnostic
        # value of a windowed join, and a summed zero cannot express it.
        per_date[date_key] = {k: coverage.get(k) for k in summable if coverage.get(k) is not None}
        if coverage.get("reason"):
            per_date[date_key]["reason"] = coverage.get("reason")
        for key, value in coverage.items():
            if key in summable and isinstance(value, (int, float)):
                merged[key] = (merged.get(key) or 0) + value
            elif key in summable_dicts and isinstance(value, Mapping):
                bucket = merged.setdefault(key, {})
                for sub_key, sub_value in value.items():
                    if isinstance(sub_value, (int, float)):
                        bucket[sub_key] = bucket.get(sub_key, 0) + sub_value
            elif key in coverage_halves and isinstance(value, Mapping):
                bucket = merged.setdefault(key, {})
                for sub_key, sub_value in value.items():
                    if sub_key == "reason":
                        # COLLECTED NOW, PRUNED AFTER THE LOOP. Whether a reason
                        # is true of the WINDOW depends on the window's summed
                        # projection, which is not known until every date has run.
                        if isinstance(sub_value, str) and sub_value.strip():
                            reasons = bucket.setdefault("reasons", [])
                            if sub_value not in reasons:
                                reasons.append(sub_value)
                    elif isinstance(sub_value, bool):
                        # A CAPABILITY, NOT A COUNT, and this branch has to come
                        # before the numeric one: `isinstance(False, int)` is True
                        # in Python, so summing would turn `supported: False` into
                        # `0` and `supported: True` into a tally of dates. First
                        # value wins -- whether the join CAN do this does not vary
                        # by date.
                        bucket.setdefault(sub_key, sub_value)
                    elif _is_coverage_identity_key(sub_key) and not isinstance(sub_value, Mapping):
                        # WHICH ARTIFACT ANSWERED, NOT HOW MANY ROWS IT ANSWERED.
                        # Summed, a week-keyed artifact consulted on seven dates
                        # served week 35 of season 14182 (fleet, 2026-10-06).
                        # Collected as a distinct set, collapsed after the loop,
                        # and kept per date so a window that straddles a week
                        # boundary says which date read which artifact.
                        seen = identities.setdefault((key, sub_key), [])
                        if sub_value not in seen:
                            seen.append(sub_value)
                        per_date[date_key].setdefault(key, {})[sub_key] = sub_value
                    elif sub_key.startswith("pct_"):
                        # A RATE, re-derived from the half's own summed counts
                        # after the loop. Summing it served pct_projected 490.7.
                        half_rates.setdefault(key, set()).add(sub_key)
                    elif isinstance(sub_value, (int, float)):
                        bucket[sub_key] = bucket.get(sub_key, 0) + sub_value
                    elif isinstance(sub_value, Mapping) and sub_value and all(
                        isinstance(v, (int, float)) and not isinstance(v, bool)
                        for v in sub_value.values()
                    ):
                        # A per-key tally (`artifact_weeks`, `unsupported_markets`)
                        # sums per key. It used to fall to "first wins" below and
                        # serve one date's tally as the window's.
                        tally = bucket.setdefault(sub_key, {})
                        if isinstance(tally, dict):
                            for tally_key, tally_value in sub_value.items():
                                tally[tally_key] = tally.get(tally_key, 0) + tally_value
                    else:
                        bucket.setdefault(sub_key, sub_value)
            elif key not in merged or merged.get(key) in (None, 0, False, ""):
                merged[key] = value

    # Re-derive every rate from the counts that ended up in `merged`, so the
    # rate and the counts beside it describe the same population. Only when both
    # terms actually merged as numbers: a rate whose denominator did not survive
    # is DROPPED rather than left holding one pass's value, because a stale rate
    # is indistinguishable from a current one at the point somebody reads it.
    for rate_key, (num_key, den_key) in derived_rates.items():
        if rate_key not in merged:
            continue
        num = merged.get(num_key)
        den = merged.get(den_key)
        if isinstance(num, (int, float)) and isinstance(den, (int, float)):
            merged[rate_key] = round(100.0 * num / den, 1) if den else 0.0
        else:
            merged.pop(rate_key, None)

    # The halves' identity fields: one distinct value stays a scalar (the shape
    # every single-date reader already parses); several become a sorted list.
    for (half, sub_key), values in identities.items():
        bucket = merged.get(half)
        if not isinstance(bucket, dict):
            continue
        if len(values) == 1:
            bucket[sub_key] = values[0]
        else:
            bucket[sub_key] = sorted(values, key=lambda v: (str(type(v)), str(v)))
    # The halves' rates, by the same table and the same drop-if-underivable rule
    # as the top level, over each half's OWN counts.
    for half, rate_keys in half_rates.items():
        bucket = merged.get(half)
        if not isinstance(bucket, dict):
            continue
        for rate_key in rate_keys:
            num_key, den_key = derived_rates.get(rate_key, (None, None))
            num = bucket.get(num_key) if num_key else None
            den = bucket.get(den_key) if den_key else None
            if isinstance(num, (int, float)) and isinstance(den, (int, float)):
                bucket[rate_key] = round(100.0 * num / den, 1) if den else 0.0
            else:
                bucket.pop(rate_key, None)

    # A HALF'S REASON IS THE WINDOW'S REASON ONLY IF THE WINDOW PROJECTED NOTHING
    # FOR THAT HALF. `#633` established this at the top level and the nested halves
    # were never covered by it, which is how `game_coverage.reason` came to serve
    # one Tuesday's "no NCAAF SmartSim2 projections for this date" beside hundreds
    # of projected rows across the rest of the window.
    for half, window_count_key in (("game_coverage", "game_rows_with_projection"),
                                   ("prop_coverage", "prop_rows_with_projection")):
        bucket = merged.get(half)
        if not isinstance(bucket, dict):
            continue
        reasons = bucket.pop("reasons", None)
        projected = bucket.get("rows_with_projection")
        if projected is None:
            projected = merged.get(window_count_key)
        if not projected and reasons:
            # SEVERAL DISTINCT REFUSALS STAY SEVERAL. Collapsing seven dates'
            # different reasons into one would be a different lie than the one
            # being fixed here.
            bucket["reason"] = reasons[0] if len(reasons) == 1 else "; ".join(reasons)
        else:
            bucket.pop("reason", None)

    if len(dates) > 1:
        merged["window_dates"] = list(dates)
        merged["per_date"] = per_date
    if errors:
        merged["date_errors"] = errors
    # A window that produced nothing anywhere must not inherit the LAST date's
    # reason as though it were the whole story -- that is how "no projections
    # for this date" came to describe a seven-date window.
    if len(dates) > 1 and not merged.get("rows_with_projection"):
        reasons = {str(v.get("reason")) for v in per_date.values() if isinstance(v, Mapping) and v.get("reason")}
        # OVERWRITE, not `or`. The per-date reason is inherited into `merged`
        # by the copy loop above, and keeping it is precisely the bug: "no
        # NCAAF SmartSim2 projections for this date" is what a seven-date
        # window reported on production, naming a date when the question was
        # about a window. The per-date reasons are preserved below.
        merged["reason"] = f"no projections across {len(dates)} window dates"
        if reasons:
            merged["reasons_by_date"] = sorted(reasons)
    elif len(dates) > 1:
        # THE OTHER HALF OF THE SAME BUG, AND THE HALF THAT WAS ACTUALLY LIVE.
        #
        # The branch above only fires when the window produced NOTHING. The case
        # `#633` describes is the opposite and far more common: a window that
        # MOSTLY SUCCEEDED, with one trailing date that legitimately has no CSV
        # yet (next week's slate, not yet generated). The copy loop above admits
        # that date's `reason` under "first non-falsy wins", nothing overwrites
        # it, and the payload then reports a failure beside its own successful
        # counts.
        #
        # MEASURED ON PRODUCTION 2026-09-10 02:41 CT, six days after `#633`
        # recorded the first half as fixed:
        #
        #     PREGAME_PROJECTION_JOIN sport=ncaaf considered=590 projected=329
        #       reason=no NCAAF SmartSim2 projections for this date
        #
        # **329 of 590 rows (55.8%) DID get a projection**, and the same line
        # says there are none. That contradiction is what made `#633` read as a
        # producer outage and get filed as "NCAAF SEASON PROJECTIONS CANNOT
        # REFRESH" -- a claim whose own item text later had to refute both
        # halves of its headline.
        #
        # A REASON IS FOR A FAILURE. A window that produced rows has nothing to
        # excuse, so the top-level field is DROPPED rather than reworded: any
        # string here is read as "this join did not work". The per-date detail
        # is not lost -- it stays in `per_date`, and the dates that really were
        # empty are named explicitly, which is the fact somebody actually wants.
        empty_dates = sorted(
            date_key
            for date_key, value in per_date.items()
            if isinstance(value, Mapping)
            and value.get("reason")
            and not value.get("rows_with_projection")
        )
        merged.pop("reason", None)
        if empty_dates:
            merged["empty_window_dates"] = empty_dates
            merged["reasons_by_date"] = sorted(
                {
                    str(per_date[date_key].get("reason"))
                    for date_key in empty_dates
                    if isinstance(per_date.get(date_key), Mapping)
                }
            )
    return merged
