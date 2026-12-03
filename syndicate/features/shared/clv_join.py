"""Join a recorded opening to the market's close, and produce `clv_pct`.

The other half of audit §7 ranked fix #1. `clv_opening_ledger` records what we
published; this resolves what the market closed at and pairs them. **No
dependency on grading, outcomes, `settle_result`, or the 367 MB chunk path** --
which is the entire point: CLV is knowable hours before any game settles, and
the settlement path has produced `matched: 0` on 8,276 records.

THE JOIN, MEASURED 2026-08-14 RATHER THAN ASSUMED. Odds history stores two
different key shapes and they need different handling:

    props (n=3374)  player_name=<lower>|market=<market>|selection=<over|under>
    game  (n=75)    event_id=<id>|home_team=<h>|away_team=<a>|market=<m>|bookmaker=<b>

Consequences that are easy to get wrong, each checked against the real payload:

- **Prop keys carry NO bookmaker.** One series per player+market+selection, so
  a prop close is book-agnostic. Our opening is at a specific book, so that
  pairing compares a book price to a market-wide close. It is still a valid CLV
  signal but it is NOT same-book, and it is labelled `book_agnostic_close`
  rather than silently averaged in.
- **Game keys carry NO side** -- `entity` names one team. It looked like only
  one side's close was recoverable, which would have made away-side CLV
  impossible. It is not: the history point's `line` dict carries BOTH, as
  `{"away_odds": "+118", "home_odds": "-150"}`. Reading that instead of
  `last_odds` is what makes both sides joinable.
- **`current_odds` is None on every point in both shapes** (6748/6748 and
  150/150). The price lives in `last_odds` and in `line`. A joiner written
  against `current_odds` would have produced zero rows and looked like a data
  outage.

THE CLOSE, and why two sources are labelled apart. `odds_refresh_tracking`
stamps `closing_line` only on an OBSERVED pregame->live transition -- measured
on mlb 2026-08-13, **18 of 1074 markets (1.7%)**. But `history_points > 0` on
**100%**, so the last pregame observation is available for essentially every
market. Those are different measurements: one is the real close, the other is
the last thing we saw before kickoff, which at a 2h pregame sweep cadence can
be well before it. Mixing them silently is the `book_margin_model` mistake --
so every row carries `close_source` and `close_age_seconds`, and a caller that
wants only gold data can filter on them.

NOTHING IS GUESSED. Every row that cannot be resolved carries a named reason
and is counted. The settlement join failed exactly here -- 4,560 `no_key_match`
of 8,276 with no per-reason breakdown deeper than the name -- so an unresolved
row here is a datum, not a silent drop.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

__all__ = [
    "compute_clv_for_date",
    "resolve_close",
    "clv_pct_from_prices",
    "attach_clv_to_rows",
]


def attach_clv_to_rows(
    rows: Any,
    date: str,
    sport: str,
    *,
    report: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Give each published recommendation its OWN `clv_pct`, joined by identity.

    **WHY THIS IS A JOIN AND NOT A NEW COMPUTATION.** `compute_clv_for_date`
    already emits one row per recorded opening, and an opening IS a published
    recommendation -- same identity, `event_id|market|player|segment|side|line|
    bookmaker`. So the per-recommendation number has existed all along; it was
    only reachable on an ops diagnostic endpoint. This attaches it to the rows a
    consumer actually reads, by key, so the two can never drift.

    **WHY NOT THE PREDICTION LEDGER.** Measured 2026-08-15: that ledger holds
    **3 records** (all sport `multi`, 0 settled) against **11,864 opportunities
    considered** the same day. Populating `PredictionResult.clv_pct` would make
    `/api/portfolio/summary.avg_clv` a real number over 3 rows -- a metric with
    no denominator, which is worse than the honest `null` it returns today.

    Mutates nothing: returns new row dicts plus a `coverage` block, because a
    CLV that silently covers 12% of a board is a number people will quote as if
    it covered all of it.

    `report` is injectable so callers (and tests) can reuse a report they
    already fetched rather than paying for the join twice.
    """
    from syndicate.features.shared.clv_opening_ledger import _opening_key

    source_rows = [row for row in (rows or ()) if isinstance(row, Mapping)]
    if report is None:
        try:
            report = compute_clv_for_date(date, sport)
        except Exception as exc:  # pragma: no cover - environment dependent
            # A board that renders must not fail because an enrichment could
            # not be computed. Absent CLV is a degraded row, not a 500.
            return {
                "rows": [dict(row) for row in source_rows],
                "coverage": {
                    "rows": len(source_rows),
                    "with_clv": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            }

    by_key: dict[str, Mapping[str, Any]] = {}
    for clv_row in (report or {}).get("rows") or ():
        if isinstance(clv_row, Mapping) and clv_row.get("key"):
            by_key[str(clv_row["key"])] = clv_row

    out: list[dict[str, Any]] = []
    matched = 0
    for row in source_rows:
        new_row = dict(row)
        key = _opening_key(row)
        clv_row = by_key.get(str(key)) if key else None
        if clv_row is not None:
            matched += 1
            # Carried alongside the number, not instead of it: a `clv_pct`
            # whose close came from another book, or from an in-play tick, is
            # not comparable to one that did not, and the row is the only place
            # a reader can see which they are holding.
            new_row["clv"] = {
                "clv_pct": clv_row.get("clv_pct"),
                "beat_close": clv_row.get("beat_close"),
                "open_price": clv_row.get("open_price"),
                "close_price": clv_row.get("close_price"),
                "close_source": clv_row.get("close_source"),
                "close_book_scope": clv_row.get("close_book_scope"),
                "close_timing": clv_row.get("close_timing"),
                "matched_bookmaker": clv_row.get("matched_bookmaker"),
            }
        out.append(new_row)

    return {
        "rows": out,
        # STATED, ALWAYS. Most published rows have no recorded opening (the
        # ledger is first-sighting-only and history is thin), so partial
        # coverage is the normal case, not an error -- but an unstated 12%
        # gets quoted as 100%.
        "coverage": {
            "rows": len(source_rows),
            "with_clv": matched,
            "unmatched": len(source_rows) - matched,
            "openings_joined": len(by_key),
            "date": str(date),
            "sport": str(sport),
        },
    }


def clv_pct_from_prices(original_price: Any, closing_price: Any) -> float | None:
    """Reuses the ledger's convention rather than inventing a second one.

    Probability points, POSITIVE means we beat the close. Taking -110 on a side
    that closes -130 is +4.1 points: the market moved toward us. Two
    conventions for one quantity is how a dashboard ends up disagreeing with a
    ledger, so this delegates.
    """
    from syndicate.features.prediction_ledger import _clv_pct_from_prices

    return _clv_pct_from_prices(original_price, closing_price)


def _as_float(value: Any) -> float | None:
    if isinstance(value, str):
        value = value.strip().replace("+", "")
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return None if parsed != parsed else parsed


def _parse_ts(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# THE SEGMENT TERM, AND WHY FULL-GAME IS SPELLED AS NOTHING
# ---------------------------------------------------------------------------
#
# `_history_key` carried no `segment`, while `_opening_key` -- the other half of
# this very join -- has always carried it. A first-five-innings moneyline and a
# nine-inning moneyline are different bets, and collided they take each other's
# close.
#
# MEASURED 2026-09-09 on production, reproducing the live report exactly
# (openings 11,577, resolved 2,007, avg_clv_pct 0.9497 -- byte-identical to
# `/api/ops/clv/report?date=2026-09-08&sport=mlb`):
#
#     3.0-3.5% of history keys span more than one segment      (09-06..09-08)
#     19 of 2,007 resolved rows (0.95%) were a SEGMENT bet priced off a
#        FULL-GAME close
#     17 of those sat in the headline `same_book` population of 231 -- 7.4%
#     avg_clv_pct 0.9497 -> 1.1479 with them removed  (-0.198pp contamination)
#
# **THE MECHANISM IS THAT h2h HAS NO LINE.** `_price_for_side` already refuses a
# pairing whose line disagrees, so a first-5 total 4.5 against a full-game 8.5
# lands in `line_mismatch` (1,260 on that date) and never reaches a row. A
# moneyline has no number to disagree about, so every first-3 and first-5 h2h
# went straight through: 18 of the 19 contaminated rows are `h2h`. A guard that
# only works where a line exists is not a segment guard.
#
# **WHY THE TERM IS OMITTED FOR FULL GAME RATHER THAN SPELLED `full`.** The
# odds-history STORE writes no segment term at all -- 4,063 of 4,063 keys on the
# 2026-09-08 mlb shard, checked rather than assumed -- because
# `odds_refresh_tracking._odds_history_market_key` appends a `field=value` part
# only when the row carries that field, and `segment` is not in its list. So
# spelling `segment=full` would orphan EVERY full-game lookup and take CLV to
# zero. Omitted, all 1,988 full-game rows keep the byte-identical key they have
# today and only a segment bet gets a new one.
#
# CONSEQUENCE, STATED RATHER THAN HIDDEN: a segment opening now looks up a key
# the store does not contain, so it resolves to nothing and is counted by name
# instead of taking a full-game price. **That is the intended direction** -- an
# unresolved bet appears in the work list, a mis-priced one appears in the P&L
# as skill -- but it is a REFUSAL, not segment CLV. Segment CLV becomes
# available the moment `_odds_history_market_key` starts emitting a `segment=`
# part for non-full rows; this key already matches it, and nothing else here
# needs to change. That producer is left alone deliberately: its keys are a
# persisted store read by the board's movement badges and by every sport, so
# widening it is its own change with its own measurement.
def _key_segment(value: Any) -> str:
    """The segment term for a history key. Empty string means full game.

    Absent is treated as full game because that is what the PRODUCER does, not
    as a convenience: it appends no part for a missing field, so a row with
    `segment="full"` and a row with no `segment` at all already produce one
    identical key at the writing end. Matching that is fidelity. Any other
    value is a different bet and gets its own term.

    The condition that invalidates this: openings that carry no `segment` field.
    There were **zero** across 47,954 production openings on 2026-09-06..09-08,
    and `compute_clv_for_date` counts them on the report (`openings_without_
    segment`) so the day that changes is visible rather than inferred.
    """
    text = str(value or "").strip().lower()
    return "" if text in ("", "full", "game", "fullgame", "full_game") else text


def _count_by(rows: Any, of: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows or ():
        label = str(of(row))
        counts[label] = counts.get(label, 0) + 1
    return counts


def _history_key(opening: Mapping[str, Any]) -> str | None:
    """The odds-history key this opening should be looked up under."""
    market = str(opening.get("market") or "").strip().lower()
    if not market:
        return None
    # Placed immediately after `market` in both shapes, which is where
    # `_odds_history_market_key` would emit it: that function walks a fixed
    # field tuple and `segment` belongs beside the market it qualifies. The
    # position is part of the contract -- these are "|"-joined strings compared
    # verbatim, so a term in the wrong place matches nothing.
    segment = _key_segment(opening.get("segment"))
    segment_part = f"|segment={segment}" if segment else ""
    player = str(opening.get("player_name") or "").strip().lower()
    if player:
        side = str(opening.get("side") or "").strip().lower()
        return f"player_name={player}|market={market}{segment_part}|selection={side}"
    event_id = str(opening.get("event_id") or "").strip()
    home = str(opening.get("home_team") or "").strip()
    away = str(opening.get("away_team") or "").strip()
    book = str(opening.get("bookmaker") or "").strip().lower()
    if not event_id:
        return None
    return (
        f"event_id={event_id}|home_team={home}|away_team={away}"
        f"|market={market}{segment_part}|bookmaker={book}"
    )


def _price_for_side(point: Mapping[str, Any], opening: Mapping[str, Any]) -> tuple[float | None, str | None]:
    """The closing price for THIS opening's side, out of one history point.

    Order matters and is not arbitrary. The `line` dict is preferred because it
    is the only place both sides of a game market exist; `last_odds` is the
    fallback and belongs to `entity` alone, so it is used only when the entity
    IS this row's side. Reading `last_odds` first would silently hand the home
    team's price to the away row -- a wrong number rather than a missing one.
    """
    side = str(opening.get("side") or "").strip().lower()
    line_block = point.get("line") if isinstance(point.get("line"), Mapping) else {}

    # THE LINE MUST MATCH, OR IT IS NOT THE SAME BET.
    #
    # The history key carries no line, and the point's `line` block does:
    # `{"away_line": 1.5, "away_odds": "-235", "home_line": -1.5,
    # "home_odds": "+180"}`. Ignoring it compared a board row at `home -5.0`
    # against a close at `home -1.5` and called the difference CLV.
    #
    # MEASURED: that produced same-book rows like `spreads home open=-122
    # close=+162` (clv -16.8) and `open=-238 close=+135` (clv -27.9). A spread
    # does not move 28 probability points; those are two different bets
    # subtracted from each other. It is the same class of error as omitting
    # `player_name` from the opening key, one level down, and it is why the
    # first same-book average read -5.01.
    #
    # An UNVERIFIABLE line is refused, not accepted. When the opening has a
    # line and the point publishes none, we cannot show they are the same bet,
    # and `learnings.md` is explicit that unknown must not fall to the
    # permissive branch. h2h has no line on either side and is unaffected.
    opening_line = _as_float(opening.get("line"))
    if opening_line is not None and side in {"home", "away", "over", "under"}:
        point_line = _as_float(line_block.get(f"{side}_line"))
        if point_line is None:
            point_line = _as_float(line_block.get("line"))
        if point_line is None:
            return None, "line_unverifiable"
        if abs(point_line - opening_line) > 1e-6:
            return None, "line_mismatch"

    if side in {"home", "away"}:
        price = _as_float((line_block or {}).get(f"{side}_odds"))
        if price is not None:
            return price, "line_block_side"
    if side in {"over", "under"}:
        for candidate in (f"{side}_odds", "price"):
            price = _as_float((line_block or {}).get(candidate))
            if price is not None:
                return price, "line_block_side" if candidate.endswith("_odds") else "line_block_price"

    # `last_odds` names whatever `entity` is. Only safe when that is us.
    entity = str(point.get("entity") or "").strip().lower()
    if side in {"home", "away"}:
        team = str(opening.get(f"{side}_team") or "").strip().lower()
        if team and entity == team:
            price = _as_float(point.get("last_odds"))
            if price is not None:
                return price, "last_odds_entity_match"
        return None, "entity_side_mismatch"

    player = str(opening.get("player_name") or "").strip().lower()
    if player:
        if entity and entity != player:
            return None, "entity_player_mismatch"
        price = _as_float(point.get("last_odds"))
        if price is not None:
            return price, "last_odds_player"
    return None, "no_price_on_point"


def _stamped_close_side(
    market_state: Mapping[str, Any], opening: Mapping[str, Any]
) -> str | None:
    """Which side the scalar `closing_price` belongs to, or None if unknowable.

    **THE STAMP IS ENTITY-SCOPED AND CARRIES NO SIDE.**
    `odds_refresh_tracking.py:1602` writes `closing_price = previous_odds`, and
    `previous_odds` is the price of `entity` — one team, not both. Measured on
    mlb 2026-08-15 across every market carrying a stamp: **`entity ==
    home_team` on 18 of 18**, so in practice the stamp is the HOME price.

    That is the whole defect this exists to close. Read as a side-blind scalar,
    an away-side opening was differenced against the home close: event
    `dbbb481a…` (Yankees @ Blue Jays) opened away `-186` and was paired with
    `+168`, which is TORONTO's price — a `-27.72` that is not CLV at all.

    Returned as a side rather than a bool so the caller can say WHY it refused.
    None means the entity could not be identified, which is refused rather than
    assumed: `learnings.md` is explicit that unknown must not take the
    permissive branch, and this is the exact shape of that rule.
    """
    entity = str(market_state.get("entity") or "").strip()
    if not entity:
        for point in market_state.get("history") or ():
            if isinstance(point, Mapping) and str(point.get("entity") or "").strip():
                entity = str(point["entity"]).strip()
                break
    if not entity:
        return None
    home = str(opening.get("home_team") or "").strip()
    away = str(opening.get("away_team") or "").strip()
    if home and entity.casefold() == home.casefold():
        return "home"
    if away and entity.casefold() == away.casefold():
        return "away"
    return None


def resolve_close(
    opening: Mapping[str, Any],
    market_state: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The close for one opening, with its provenance and its age."""
    out: dict[str, Any] = {
        "close_price": None,
        "close_source": None,
        "close_captured_at": None,
        "close_age_seconds": None,
        "unresolved_reason": None,
    }
    if not isinstance(market_state, Mapping):
        out["unresolved_reason"] = "no_market_in_history"
        return out

    commence = _parse_ts(opening.get("commence_time"))
    is_prop = bool(str(opening.get("player_name") or "").strip())

    # 1. The real close, where the transition was actually observed.
    stamped = _as_float(market_state.get("closing_price"))
    if stamped is None:
        stamped = _as_float(market_state.get("closing_line"))
    # THE STAMP IS ONLY USABLE FOR THE SIDE IT BELONGS TO.
    #
    # Unlike a history point, the stamp has no `line` block, so there is nothing
    # to resolve the other side from — `_price_for_side` cannot help here. The
    # only sound move is to use it when this opening IS the entity's side and
    # otherwise fall through to `last_pregame_quote`, which reads the `line`
    # block and is side-aware by construction. That fallback is not a
    # degradation: it is the path that was already producing every correct row
    # (measured 100%/100% — every contaminated row was `observed_transition`,
    # every clean one `last_pregame_quote`).
    #
    # Falling through rather than refusing outright matters: a home-side opening
    # keeps its real observed close, and an away-side one gets a correct
    # side-aware close instead of a wrong number. Nothing is fabricated either way.
    stamped_side = _stamped_close_side(market_state, opening) if stamped is not None else None
    opening_side = str(opening.get("side") or "").strip().lower()
    if stamped is not None and (stamped_side is None or stamped_side != opening_side):
        # Counted by name on the row so the fallback is visible rather than
        # silent. `totals` lands here by design: its sides are over/under while
        # the entity is a team, so the stamp can never be attributed to a side.
        out["stamped_close_skipped"] = (
            "stamped_close_entity_unknown" if stamped_side is None
            else f"stamped_close_is_{stamped_side}_side"
        )
        stamped = None

    if stamped is not None and not is_prop:
        # Only trusted for game markets: `closing_line` for a prop is the LINE
        # (e.g. 1.5), not a price, and treating it as one would fabricate a
        # closing price of +150 out of a 1.5 total-bases line.
        captured = market_state.get("closing_captured_at")
        out.update(
            close_price=stamped,
            close_source="observed_transition",
            close_captured_at=captured,
        )
        stamp_ts = _parse_ts(captured)
        if commence and stamp_ts:
            out["close_age_seconds"] = round((commence - stamp_ts).total_seconds(), 1)
        return out

    # 2. Otherwise the last observation strictly BEFORE kickoff.
    history = market_state.get("history")
    if not isinstance(history, list) or not history:
        out["unresolved_reason"] = "no_history_points"
        return out

    best: tuple[datetime, Mapping[str, Any]] | None = None
    for point in history:
        if not isinstance(point, Mapping):
            continue
        stamp = _parse_ts(point.get("captured_at")) or _parse_ts(point.get("snapshot_ts"))
        if stamp is None:
            continue
        if commence is not None and stamp >= commence:
            continue
        if best is None or stamp > best[0]:
            best = (stamp, point)

    if best is None:
        # Every observation was at or after kickoff. That is not a close.
        out["unresolved_reason"] = "no_pregame_observation"
        return out

    stamp, point = best
    price, how = _price_for_side(point, opening)
    if price is None:
        out["unresolved_reason"] = how or "no_price_on_point"
        return out
    out.update(
        close_price=price,
        close_source="last_pregame_quote",
        close_captured_at=stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        close_price_field=how,
    )
    if commence:
        out["close_age_seconds"] = round((commence - stamp).total_seconds(), 1)
    if str(opening.get("player_name") or "").strip():
        # Prop history has no bookmaker, so this close is market-wide while the
        # opening is one book's. Stated on the row, never averaged in silently.
        out["close_book_scope"] = "book_agnostic_close"
    else:
        out["close_book_scope"] = "same_book"
    return out


# ---------------------------------------------------------------------------
# THE SECOND CLOSE SOURCE: THE PER-BOOK QUOTE LOG
# ---------------------------------------------------------------------------
#
# Odds history is the only close source above, and for three sports it has
# nothing to give. MEASURED 2026-09-21 (lane `clv-close-from-book-quotes`):
#
#     sport  date        openings  resolved  every unresolved row
#     ncaaf  2026-09-20     1,815         0  no_market_in_history / segment_absent
#     wnba   2026-09-20     7,271         0  (same)
#     nfl    2026-09-20     9,490         0  (same)
#
# NFL and NCAAF have never had an odds-history shard on web. WNBA had one on
# 08-20 / 08-27 / 08-29 and still resolved 0 of 1,165 / 2,449 / 2,723: its game
# keys carry a 33-character event id against the opening's 32, its props use a
# `game_id|home|away|player|team_tri|market=player_prop|stat=` shape this join
# never builds, and alternates are absent altogether. Making that store write
# more often would not move one of those rows.
#
# `odds_book_quotes` is the store built for exactly this -- one row per (event,
# book, market, selection, line) CHANGE, with `commence_time` on every row -- and
# its identity fields are the opening key's own. Exact same-book key coverage of
# the 2026-09-20 openings, read from the production state sidecars: wnba 98.9%,
# nfl 92.0% (+6.6% at another book only). Nothing here needed a translation
# table; `side` and `selection` already share one vocabulary.
#
# It is a FALLBACK, and only for a market history does not have. A market history
# HAS and that failed on its line, its clock or its side keeps that diagnosis:
# widening `_QUOTE_FALLBACK_REASONS` changes rows that resolve today, which is
# its own measurement.
BOOK_QUOTES_CLOSE_SOURCE = "book_quotes_last_pregame"
_QUOTE_FALLBACK_REASONS = frozenset({"no_market_in_history"})

# THE QUOTE LOG IS ASKED WHENEVER HISTORY'S BEST IS NOT OUR OWN BOOK'S CLOSE.
#
# The fallback rule above assumes history's answer is the better one whenever
# history holds the market. Two cases where it is not, both MEASURED on the fleet
# ledger 2026-10-22 (lane `venue-prop-close-coverage`), settled MLB orders:
#
# PROPS. The prop series is keyed `player_name|market|selection` -- no event,
# no book -- so its best case is `book_agnostic_close` and the headline never
# counts it. paper:kalshi 209 prop orders: history gave 62 book-agnostic closes,
# 5 same-book, and refused 97 as `no_pregame_observation` (2026-10-03's Ozzie
# Albies hits series starts at 22:13Z, two hours after first pitch). The quote
# log held a same-book KALSHI pregame close for 97 of those 97 and 55 of the 62;
# Polymarket 89 orders, 2 same-book, and the quote log held 31 of 33 and 34 of
# 36. The close was captured all along and lost at resolution.
#
# GAME MARKETS AT A BOOK HISTORY DOES NOT TRACK. History follows a few
# mainstream books, so a Novig or Kalshi opening resolves "same-book" through
# `book_prices` -- our DraftKings price against DraftKings' close. That pair is
# unbiased for the OPENING, but a placed order filled at Novig, and against its
# fill the DraftKings close is another book's (`order_clv._order_scope`). The
# quote log usually holds the venue's own close.
#
# So the closes are RANKED, and the quote log replaces history's only with a
# higher rank: the opening's own book > another book we priced > any biased
# scope. A history refusal of a prop is asked too, except the clock refusals
# decided before any source (`opened_in_play`, `not_started`).
_NOT_ASKED_OF_QUOTES = frozenset({"opened_in_play", "not_started"})


def _is_prop(opening: Mapping[str, Any]) -> bool:
    return bool(str(opening.get("player_name") or "").strip())


def _close_rank(opening: Mapping[str, Any], resolved: Mapping[str, Any]) -> int:
    """2 = same-book at the opening's own book, 1 = same-book elsewhere, 0 = biased or none."""
    if resolved.get("close_price") is None or resolved.get("close_book_scope") != "same_book":
        return 0
    own = str(opening.get("bookmaker") or "").strip().lower()
    close_book = str(
        resolved.get("close_bookmaker") or resolved.get("matched_bookmaker") or own
    ).strip().lower()
    return 2 if own and close_book == own else 1


def _wants_quote_close(opening: Mapping[str, Any], resolved: Mapping[str, Any]) -> bool:
    if resolved.get("close_price") is None:
        reason = resolved.get("unresolved_reason")
        if reason in _QUOTE_FALLBACK_REASONS:
            return True
        return (
            _is_prop(opening)
            and bool(str(opening.get("event_id") or "").strip())
            and reason not in _NOT_ASKED_OF_QUOTES
        )
    if not str(opening.get("event_id") or "").strip():
        return False
    return _close_rank(opening, resolved) < 2


def _quote_close_choice(
    opening: Mapping[str, Any], history: dict[str, Any], quote: dict[str, Any]
) -> dict[str, Any]:
    """History's close or the quote log's, for one opening history could not settle best.

    A market history does not hold (`no_market_in_history`) takes the quote
    log's answer whole, reason included -- unchanged from before. Otherwise the
    quote log's close is taken only when it OUTRANKS history's and was observed
    after the opening: a same-book close whose last sighting precedes the
    opening is refused downstream (`quotes_unchanged_since_open`), and taking it
    would trade a usable close for a refusal. Failing that, history's close
    stands; then any quote-log close (labelled by its own scope); and with
    neither, HISTORY's reason -- it holds the market, so its diagnosis is the one
    with a remedy attached.
    """
    if history.get("close_price") is None and history.get("unresolved_reason") in _QUOTE_FALLBACK_REASONS:
        return quote
    if _close_rank(opening, quote) > _close_rank(opening, history):
        open_at = _parse_ts(opening.get("captured_at"))
        close_at = _parse_ts(quote.get("close_captured_at"))
        if open_at is None or close_at is None or close_at > open_at:
            return quote
    if history.get("close_price") is not None:
        return history
    if quote.get("close_price") is not None:
        return quote
    return history


_QUOTE_EVENT_ID_RE = re.compile(r'"event_id"\s*:\s*"([^"]*)"')

# (sport, central kickoff date, event ids wanted) -> that shard's rows, or None
# when the shard does not exist. Injectable so tests never touch a disk.
QuoteRowsLoader = Callable[[str, str, frozenset], "Iterable[Mapping[str, Any]] | None"]


def _quote_line(value: Any) -> float | None:
    parsed = _as_float(value)
    return None if parsed is None else round(parsed, 3)


def _quote_match_key(
    *, event_id: Any, market: Any, segment: Any, selection: Any, player: Any, line: Any
) -> tuple[str, str, str, str, str, float | None]:
    """Everything that makes two quotes the SAME BET, and nothing about the book.

    Book is left out on purpose: it is the dimension the resolver chooses along
    (same book, then another book we priced, then any book), so it must not be
    part of what decides whether two rows are the same bet.
    """
    return (
        str(event_id or "").strip(),
        str(market or "").strip().lower(),
        _key_segment(segment),
        str(selection or "").strip().lower(),
        str(player or "").strip().casefold(),
        _quote_line(line),
    )


def _opening_quote_key(opening: Mapping[str, Any]) -> tuple[str, str, str, str, str, float | None]:
    return _quote_match_key(
        event_id=opening.get("event_id"),
        market=opening.get("market"),
        segment=opening.get("segment"),
        selection=opening.get("side"),
        player=opening.get("player_name"),
        line=opening.get("line"),
    )


def _row_quote_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, str, float | None]:
    return _quote_match_key(
        event_id=row.get("event_id"),
        market=row.get("market"),
        segment=row.get("segment"),
        selection=row.get("selection"),
        player=row.get("player_name"),
        line=row.get("line"),
    )


# ---------------------------------------------------------------------------
# THE CLOSE'S OWN SPREAD, AND THE FAIR CLOSE BESIDE IT [2026-11-27, lane clv-fair-close]
# ---------------------------------------------------------------------------
#
# A quoted close is not the market's probability. A venue quote is an ASK
# (`kalshi_odds_refresh` stamps `yes_ask` as the price), and a sportsbook price
# carries its vig, so the close we difference against sits above fair by about
# half the book's overround. MEASURED 2026-11-27 by replaying this code over the
# fleet's quote log for the 30-day decided live orders (lane clv-fair-close): 419
# of 571 same-book closes could be de-vigged. Their overround was +1.49 pp
# [+1.26, +1.73], and CLV read +0.56 [+0.16, +0.96] against the quoted close but
# -0.27 [-0.62, +0.08] against the fair one (-2.04 net of fees), game-clustered.
# So "beats the close" was the spread. (The first, unbounded reading, 274f3e2bc,
# said +2.69 / -0.74: it summed sets far outside `_FAIR_TOTAL_RANGE` and missed
# every spread's other side.)
#
# So the resolver also keeps, AT THE SAME BOOK, the last pregame quote of every
# other selection of the bet's market. The close then carries its overround and
# its fair probability BESIDE the quoted price, which it never replaces. Per
# learnings 2026-10-26 the per-book close comes from this log (captured_at <
# commence), never from `closing_lines`, which mixes books across one prop's sides.
#
# WHICH ROWS ARE THE OTHER SIDE. A total or a prop: the other selection at the SAME
# line and player. A spread: the other team at the NEGATED line -- home -7.5 is the
# complement of away +7.5, not of away -7.5. Measured on the fleet's log
# 2026-11-27, the other side sat at the negated line for 66 of 73 Kalshi spread
# bets. A moneyline: every selection, the draw included.
_SPREAD_MARKET_TOKENS = ("spread", "handicap")
_OTHER_TEAM = {"home": "away", "away": "home"}
# Selection sets that make up a whole market. Any other set is not de-vigged.
_COMPLETE_SELECTION_SETS = (
    frozenset({"over", "under"}),
    frozenset({"yes", "no"}),
    frozenset({"home", "away"}),
    frozenset({"home", "away", "draw"}),
)
# A home/away pair is a whole moneyline only where the game cannot be drawn.
_DRAW_SPORTS = frozenset({"soccer"})
# A lay price is not a back price, so lay markets (`h2h_lay`) are never summed.
# Matched as a WORD of the market name: as a substring, "lay" is inside "player",
# and refused every prop (caught by this lane's prop test before it shipped).
_NO_FAIR_MARKET_WORDS = frozenset({"lay"})
_MARKET_WORD_RE = re.compile(r"[^a-z0-9]+")
# Outside this range the summed quotes are not one market at one instant (a
# pulled or placeholder side), so no fair price is claimed. MEASURED on the
# study's 398 covered closes: median 1.010, p05 0.990, p95 1.150; 17 of 398
# (4.3%) fell outside [0.90, 1.25], from 0.80 to 1.50.
_FAIR_TOTAL_RANGE = (0.90, 1.25)
# What a quote-log close carries for this, and what `compute_clv_for_date` and
# `order_clv` copy through. ONLY on quote-log closes, so a row resolved from odds
# history is byte-identical to what it was before.
QUOTE_FAIR_FIELDS = (
    "close_overround_pp",
    "close_fair_prob",
    "close_fair_reason",
    "close_other_age_seconds",
)


def _is_spread_market(market: str) -> bool:
    return any(token in market for token in _SPREAD_MARKET_TOKENS)


def _quote_market_group(key: tuple) -> tuple | None:
    """The market one quote key belongs to: the same value for every selection in it.

    None when this key's complement cannot be named -- a spread selection that is
    not home/away, or a spread with no line.
    """
    event, market, segment, selection, player, line = key
    if _is_spread_market(market):
        if selection not in _OTHER_TEAM or line is None:
            return None
        home_line = line if selection == "home" else _quote_line(-line)
        return (event, market, segment, player, home_line)
    return (event, market, segment, player, line)


def _fair_close(
    selection: str,
    close_price: Any,
    others: Mapping[str, Any],
    *,
    market: str,
    sport: str,
) -> tuple[float | None, float | None, str | None]:
    """(overround in pp, fair probability, reason) for one close and the same book's other selections.

    The reason is None exactly when both numbers are present. Never raises.
    """
    from syndicate.features.prediction_ledger import _implied_from_price

    if _NO_FAIR_MARKET_WORDS.intersection(_MARKET_WORD_RE.split(market)):
        return None, None, "close_selection_set_unrecognized"
    if not others:
        return None, None, "close_other_side_absent"
    selections = frozenset(others) | {selection}
    if selections not in _COMPLETE_SELECTION_SETS:
        return None, None, "close_selection_set_unrecognized"
    if selections == frozenset({"home", "away"}) and not _is_spread_market(market) and (
        sport in _DRAW_SPORTS or "3_way" in market
    ):
        return None, None, "close_draw_absent"
    ours = _implied_from_price(close_price)
    theirs = [_implied_from_price(price) for price in others.values()]
    if ours is None or any(price is None for price in theirs):
        return None, None, "close_other_price_unreadable"
    total = ours + sum(theirs)
    low, high = _FAIR_TOTAL_RANGE
    if not low <= total <= high:
        return None, None, "close_overround_implausible"
    return round((total - 1.0) * 100.0, 4), round(ours / total, 6), None


def _candidate_shard_dates(commence_time: Any) -> tuple[str, ...]:
    """The shards one kickoff's quotes can be in: its Central date, then its UTC date.

    `odds_book_quotes.kickoff_shard_date` files by the CENTRAL day, and that is
    the date asked first. But a writer that keyed by UTC put every kickoff after
    7 PM Central in the NEXT day's shard -- MEASURED 2026-09-21: 635 of 635
    unmatched NCAAF openings on the 09-20 board were 11 Saturday games at
    00:00-03:00Z whose game lines sat in `2026-09-20` while their props sat in
    `2026-09-19` (`fetch_ncaaf_oddsapi_game_lines.py` used `commence_time[:10]`).
    Fixing the writer stops new misfiles; reading both is what recovers the ones
    already on disk. Identical for a daytime kickoff, so it costs nothing there.
    """
    from syndicate.features.shared.odds_book_quotes import kickoff_shard_date

    central = kickoff_shard_date({"commence_time": commence_time})
    if not central:
        return ()
    kickoff = _parse_ts(commence_time)
    utc = kickoff.astimezone(timezone.utc).date().isoformat() if kickoff is not None else central
    return (central,) if utc == central else (central, utc)


def _opened_in_play(opening: Mapping[str, Any]) -> bool:
    """Recorded at or after its own kickoff -- judged on the OPENING's clock."""
    kickoff = _parse_ts(opening.get("commence_time"))
    opened = _parse_ts(opening.get("captured_at"))
    return kickoff is not None and opened is not None and opened >= kickoff


def _iter_quote_rows(path: Path, event_ids: frozenset) -> Iterator[dict[str, Any]]:
    """Stream one shard, PARSING only the rows for `event_ids`.

    The shards are large -- ncaaf 2026-09-19 is 186 MB, nfl 2026-09-20 110 MB --
    and this runs on web. Nothing is cached and nothing is retained here, so
    memory is whatever the caller keeps (one row per needed key and book); the
    event-id test on the raw line keeps `json.loads` off every other event's
    rows. A read error mid-file RAISES rather than ending quietly: a truncated
    read would hand back an EARLIER price as the "last before kickoff", which is
    a wrong close, not a missing one.
    """
    handle = gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz" else path.open("r", encoding="utf-8")
    with handle:
        for line in handle:
            match = _QUOTE_EVENT_ID_RE.search(line)
            if match is None or match.group(1) not in event_ids:
                continue
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                yield parsed


def read_quote_rows_for_events(
    sport: str, shard_date: str, event_ids: frozenset
) -> Iterable[Mapping[str, Any]] | None:
    """The default `QuoteRowsLoader`: the production shard, or None if absent."""
    from syndicate.features.shared.odds_book_quotes import resolve_book_quotes_path

    path = resolve_book_quotes_path(sport, shard_date)
    if not path.is_file():
        return None
    return _iter_quote_rows(path, event_ids)


# (sport, central kickoff date, state keys wanted) -> {key: (price, last_seen)}
# for those keys, or None when the shard has no state file.
QuoteStateReader = Callable[[str, str, frozenset], "Mapping[str, tuple[Any, str]] | None"]

_STATE_ENTRY_RE = re.compile(r'("(?:[^"\\]|\\.)*"):\[([^\[\]]*)\]')


def read_quote_state_for_keys(
    sport: str, shard_date: str, keys: frozenset
) -> Mapping[str, tuple[Any, str]] | None:
    """The default `QuoteStateReader`: last-seen entries from a shard's sidecar.

    The sidecar is one JSON object, `{quote_key: [line, price, last_seen]}`, and
    `last_seen` moves on EVERY poll that sees the price unchanged -- which is
    exactly the observation the change log itself never writes. Read by scanning
    the raw text rather than `json.loads`-ing it: ncaaf 2026-09-19's is 11.4 MB
    and 88,809 keys, and only the handful asked for are materialised. Keys are
    matched in their JSON-encoded form because the writer escapes non-ASCII
    (`Jos\\u00e9`), so a decoded name would never match the file's bytes.
    """
    from syndicate.features.shared.odds_book_quotes import book_quotes_path

    path = book_quotes_path(sport, shard_date).with_suffix(".state.json")
    if not path.is_file():
        return None
    wanted = {json.dumps(key): key for key in keys}
    found: dict[str, tuple[Any, str]] = {}
    text = path.read_text(encoding="utf-8")
    for match in _STATE_ENTRY_RE.finditer(text):
        key = wanted.get(match.group(1))
        if key is None:
            continue
        try:
            value = json.loads("[" + match.group(2) + "]")
        except ValueError:
            continue
        if len(value) >= 3 and value[2]:
            found[key] = (value[1], str(value[2]))
    return found


def _resolve_from_quotes(
    opening: Mapping[str, Any],
    by_book: Mapping[str, tuple[datetime, float, datetime, str, str]] | None,
    *,
    seen: bool,
    siblings: Mapping[str, Mapping[str, tuple[datetime, float]]] | None = None,
    sport: str = "",
) -> dict[str, Any]:
    """The close for one opening out of the quote log, same-book first.

    The order is the history path's order and for the same reason: a same-book
    pair is the only comparison free of the best-of-N selection effect, so it is
    exhausted -- including our OWN price at another book we quoted
    (`book_prices`) -- before any other book's close is allowed in, and that one
    is labelled `different_book_close` so the headline never counts it.

    `siblings` is book -> selection -> (last pregame stamp, price) for every
    selection of this bet's market (see `_quote_market_group`), or None when the
    complement cannot be named. From it the close also carries
    `QUOTE_FAIR_FIELDS`, at the chosen book only; the quoted close is unchanged.
    """
    out: dict[str, Any] = {
        "close_price": None,
        "close_source": None,
        "close_captured_at": None,
        "close_age_seconds": None,
        "unresolved_reason": None,
    }
    if not by_book:
        # Two different facts: the bet was never quoted, or it was only quoted
        # once the game had started. Neither is a close; they are counted apart.
        out["unresolved_reason"] = "quotes_no_pregame_quote" if seen else "quotes_no_matching_quote"
        return out

    best_book = str(opening.get("bookmaker") or "").strip().lower()
    chosen_book: str | None = None
    scope = "same_book"
    override: Any = None
    if best_book and best_book in by_book:
        chosen_book = best_book
    else:
        book_prices = opening.get("book_prices")
        if isinstance(book_prices, Mapping):
            ours = {str(book).strip().lower(): price for book, price in book_prices.items()}
            for book in sorted(ours):
                if book in by_book and _as_float(ours[book]) is not None:
                    chosen_book, override = book, ours[book]
                    break
    if chosen_book is None:
        scope = "different_book_close"
        # Deterministic: the most recently observed book, ties by name.
        chosen_book = max(by_book, key=lambda book: (by_book[book][0], book))

    stamp, price, commence, state_key, source_shard = by_book[chosen_book]
    out.update(
        close_price=price,
        close_source=BOOK_QUOTES_CLOSE_SOURCE,
        close_captured_at=stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        # Time since this price last MOVED, not since we last looked: the quote
        # log is a change log. A market motionless for an hour before kickoff
        # reads 3600 here while being perfectly current.
        close_age_seconds=round((commence - stamp).total_seconds(), 1),
        close_price_field="book_quote_price",
        close_book_scope=scope,
        close_bookmaker=chosen_book,
    )
    if override is not None:
        out["matched_bookmaker"] = chosen_book
        out["open_price_override"] = override
    # THE CLOSE'S OWN SPREAD, at the book the close came from (see QUOTE_FAIR_FIELDS).
    key = _opening_quote_key(opening)
    if siblings is None:
        overround, fair, fair_reason, oldest = None, None, "close_selection_set_unrecognized", None
    else:
        at_book = siblings.get(chosen_book) or {}
        others = {sel: entry[1] for sel, entry in at_book.items() if sel != key[3]}
        stamps = [entry[0] for sel, entry in at_book.items() if sel != key[3]]
        oldest = min(stamps) if stamps else None
        overround, fair, fair_reason = _fair_close(
            key[3], price, others, market=key[1], sport=str(sport or "").strip().lower()
        )
    out.update(
        close_overround_pp=overround,
        close_fair_prob=fair,
        close_fair_reason=fair_reason,
        close_other_age_seconds=(
            round((commence - oldest).total_seconds(), 1)
            if fair is not None and oldest is not None
            else None
        ),
    )
    # Internal: what `_confirm_unchanged_closes` needs to look this close up in
    # the sidecar. Never copied onto a report row.
    out["_quote_state_key"] = state_key
    out["_quote_commence"] = commence
    out["_quote_shard"] = source_shard
    return out


# ---------------------------------------------------------------------------
# A PERSISTED CLOSE INDEX FOR PAST QUOTE SHARDS  [2026-12-03, lane clv-fair-close, default OFF]
# ---------------------------------------------------------------------------
#
# The settlement straggler sweep re-streams every past date's quote shard on EVERY
# board build, and nothing here is cached. MEASURED on refresh-worker 11-27..12-03:
# 205-683 `CLV_QUOTES_FALLBACK` calls a day costing 547-3,200 s a day, the slow ones
# soccer stragglers parsing 1-2 M rows for 20-119 s each (11-29 18:33Z: 2026-11-28
# soccer 119.5 s, 1,085,561 rows). Lane layer2-board-slate-cost put ~100-280 s of
# that on a fresh board child's first build after each respawn.
#
# A past shard is (nearly) immutable, so its answer to "the latest pregame quote of
# key K at book B" does not depend on WHICH openings ask. This index reads the shard
# once per version (path, size, mtime_ns), keeps that answer for every key, and is
# persisted under the reports root so a respawned child starts warm. It is built to
# give the SAME `shard_best` / `shard_siblings` / `shard_seen` as the streaming loop
# for any (needed, groups): entries keep their row ordinal so ties resolve exactly as
# the stream does (first row at the latest stamp wins), entries are bucketed by the
# event id the stream's raw-line filter matched, and rows with no `commence_time` of
# their own -- whose kickoff the stream takes from the OPENING -- are kept raw and
# replayed against the caller's needed/groups.
#
# Absent = off = today. Only shards at least `_CLOSE_INDEX_MIN_AGE_DAYS` old are
# indexed: today's shards still grow, and a full unfiltered parse of a growing shard
# on every build would cost more than the filtered stream it replaces.

CLOSE_INDEX_ENV = "SYNDICATE_CLV_QUOTE_CLOSE_INDEX"
_CLOSE_INDEX_MIN_AGE_DAYS = 2
_CLOSE_INDEX_VERSION = 1
_CLOSE_INDEX_MEMO: dict[tuple[str, str], tuple[tuple, dict[str, Any]]] = {}
_CLOSE_INDEX_MEMO_MAX = 64


def close_index_enabled() -> bool:
    return str(os.environ.get(CLOSE_INDEX_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def _close_index_eligible(shard: str, cutoff: datetime) -> bool:
    try:
        shard_day = datetime.strptime(shard, "%Y-%m-%d").date()
    except ValueError:
        return False
    return (cutoff.date() - shard_day).days >= _CLOSE_INDEX_MIN_AGE_DAYS


def _close_index_dir() -> Path:
    from syndicate.features.shared.refresh_state_store import reports_root

    return reports_root() / "clv_quote_close_index"


def _ts_out(value: datetime) -> str:
    return value.isoformat()


def _build_close_index(path: Path) -> dict[str, Any]:
    """One full pass over a shard. Mirrors `_iter_quote_rows` and the streaming loop row for row."""
    best: dict[str, dict[str, list]] = {}  # "ev\x1fkeyjson" -> book -> [stamp, price, commence, qkey, ord]
    sib: dict[str, dict[str, dict[str, list]]] = {}  # "ev\x1fgroupjson" -> book -> selection -> [stamp, price, ord]
    seen: dict[str, int] = {}  # "ev\x1fkeyjson" -> 1 (a row of this key reached the seen test)
    raw: list[list] = []  # [ev, key, book, price, stamp, qkey, ord] for rows without their own commence
    from syndicate.features.shared.odds_book_quotes import quote_key

    ordinal = 0
    handle = gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz" else path.open("r", encoding="utf-8")
    with handle:
        for line in handle:
            match = _QUOTE_EVENT_ID_RE.search(line)
            if match is None:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            ordinal += 1
            event = match.group(1)
            key = _row_quote_key(row)
            book = str(row.get("bookmaker") or "").strip().lower()
            price = _as_float(row.get("price"))
            if not book or price is None:
                continue
            stamp = _parse_ts(row.get("captured_at")) or _parse_ts(row.get("snapshot_ts"))
            if stamp is None:
                continue
            commence = _parse_ts(row.get("commence_time"))
            if commence is None:
                raw.append([event, list(key), book, price, _ts_out(stamp), quote_key(row), ordinal])
                continue
            kid = event + "\x1f" + json.dumps(list(key))
            group = _quote_market_group(key)
            if group is not None and stamp < commence:
                gid = event + "\x1f" + json.dumps(list(group))
                by_selection = sib.setdefault(gid, {}).setdefault(book, {})
                held = by_selection.get(key[3])
                if held is None or stamp > _parse_ts(held[0]):
                    by_selection[key[3]] = [_ts_out(stamp), price, ordinal]
            seen[kid] = 1
            if stamp >= commence:
                continue
            slot = best.setdefault(kid, {})
            previous = slot.get(book)
            if previous is None or stamp > _parse_ts(previous[0]):
                slot[book] = [_ts_out(stamp), price, _ts_out(commence), quote_key(row), ordinal]
    return {"version": _CLOSE_INDEX_VERSION, "best": best, "sib": sib, "seen": seen, "raw": raw, "rows": ordinal}


def _close_index_for(sport: str, shard: str) -> dict[str, Any] | None:
    """The shard's index, from memory, disk, or one build; None when the shard is absent."""
    from syndicate.features.shared.odds_book_quotes import resolve_book_quotes_path

    path = resolve_book_quotes_path(sport, shard)
    if not path.is_file():
        return None
    stat = path.stat()
    version = (str(path), int(stat.st_size), int(stat.st_mtime_ns), _CLOSE_INDEX_VERSION)
    memo = _CLOSE_INDEX_MEMO.get((sport, shard))
    if memo is not None and memo[0] == version:
        return memo[1]
    target = _close_index_dir() / sport / f"{shard}.json.gz"
    index: dict[str, Any] | None = None
    try:
        with gzip.open(target, "rt", encoding="utf-8") as handle:
            stored = json.load(handle)
        if tuple(stored.get("source") or ()) == version:
            index = stored
    except (OSError, ValueError, EOFError):
        index = None
    if index is None:
        index = _build_close_index(path)
        index["source"] = list(version)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + f".tmp{os.getpid()}")
            with gzip.open(temp, "wt", encoding="utf-8") as handle:
                json.dump(index, handle, separators=(",", ":"))
            os.replace(temp, target)
        except OSError as exc:
            print(f"[clv_join] CLV_CLOSE_INDEX_NOT_SAVED sport={sport} shard={shard} {type(exc).__name__}: {exc}",
                  flush=True)
    while len(_CLOSE_INDEX_MEMO) >= _CLOSE_INDEX_MEMO_MAX:
        _CLOSE_INDEX_MEMO.pop(next(iter(_CLOSE_INDEX_MEMO)))
    _CLOSE_INDEX_MEMO[(sport, shard)] = (version, index)
    return index


def _key_from_json(text: str) -> tuple:
    return tuple(json.loads(text))


def _apply_close_index(
    index: Mapping[str, Any],
    shard: str,
    needed: Mapping[tuple, datetime | None],
    groups: Mapping[tuple, datetime | None],
    events: frozenset,
) -> tuple[dict, dict, set]:
    """`shard_best`, `shard_siblings`, `shard_seen` exactly as the streaming loop builds them."""
    # Candidates carry their ordinal: the stream keeps the FIRST row at the latest stamp.
    best_c: dict[tuple, dict[str, tuple]] = {}
    sib_c: dict[tuple, dict[str, dict[str, tuple]]] = {}
    shard_seen: set[tuple] = set()

    def offer_best(key, book, stamp, price, commence, qkey, ordinal):
        slot = best_c.setdefault(key, {})
        held = slot.get(book)
        if held is None or stamp > held[0] or (stamp == held[0] and ordinal < held[5]):
            slot[book] = (stamp, price, commence, qkey, shard, ordinal)

    def offer_sib(group, book, selection, stamp, price, ordinal):
        slot = sib_c.setdefault(group, {}).setdefault(book, {})
        held = slot.get(selection)
        if held is None or stamp > held[0] or (stamp == held[0] and ordinal < held[2]):
            slot[selection] = (stamp, price, ordinal)

    for kid, books in (index.get("best") or {}).items():
        event, _, ktext = kid.partition("\x1f")
        if event not in events:
            continue
        key = _key_from_json(ktext)
        if key not in needed:
            continue
        for book, (stamp, price, commence, qkey, ordinal) in books.items():
            offer_best(key, book, _parse_ts(stamp), price, _parse_ts(commence), qkey, ordinal)
    for kid in index.get("seen") or {}:
        event, _, ktext = kid.partition("\x1f")
        if event in events:
            key = _key_from_json(ktext)
            if key in needed:
                shard_seen.add(key)
    if groups:
        for gid, books in (index.get("sib") or {}).items():
            event, _, gtext = gid.partition("\x1f")
            if event not in events:
                continue
            group = _key_from_json(gtext)
            if group not in groups:
                continue
            for book, by_selection in books.items():
                for selection, (stamp, price, ordinal) in by_selection.items():
                    offer_sib(group, book, selection, _parse_ts(stamp), price, ordinal)
    for event, key_list, book, price, stamp_text, qkey, ordinal in index.get("raw") or ():
        if event not in events:
            continue
        key = tuple(key_list)
        wanted = key in needed
        group = _quote_market_group(key) if groups else None
        in_group = group is not None and group in groups
        if not wanted and not in_group:
            continue
        commence = needed[key] if wanted else groups[group]
        stamp = _parse_ts(stamp_text)
        if commence is None:
            continue
        if in_group and stamp < commence:
            offer_sib(group, book, key[3], stamp, price, ordinal)
        if not wanted:
            continue
        shard_seen.add(key)
        if stamp >= commence:
            continue
        offer_best(key, book, stamp, price, commence, qkey, ordinal)
    shard_best = {key: {book: entry[:5] for book, entry in books.items()} for key, books in best_c.items()}
    shard_siblings = {
        group: {book: {sel: entry[:2] for sel, entry in by_sel.items()} for book, by_sel in books.items()}
        for group, books in sib_c.items()
    }
    return shard_best, shard_siblings, shard_seen


def _quote_closes_for_openings(
    pending: list[Mapping[str, Any]],
    sport: str,
    loader: QuoteRowsLoader,
    *,
    now: datetime | None = None,
    state_reader: QuoteStateReader | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Resolve each pending opening from the quote log, one shard read per date.

    ONLY GAMES THAT HAVE STARTED. A game that has not kicked off has no close
    yet -- its "last quote before kickoff" is just the current price, and
    differencing an opening against it is not CLV. So those openings are named
    `not_started` and their shards are never opened. This is also what
    bounds the cost where it matters most: `portfolio_commit` reaches this
    through `order_clv` on EVERY board build on refresh-worker, for today's
    date, whose openings mostly point at future kickoffs (ncaaf's board carries
    five days of games). Without it, each build would stream every one of
    those shards to produce provisional numbers nobody should read.
    """
    from syndicate.features.shared.odds_book_quotes import quote_key

    started = time.perf_counter()
    cutoff = now or datetime.now(timezone.utc)
    stats: dict[str, Any] = {
        "attempted": len(pending),
        "resolved": 0,
        "not_started": 0,
        "opened_in_play": 0,
        "confirmed_by_last_seen": 0,
        "shards_read": [],
        "shards_absent": [],
        "shards_failed": {},
        "rows_parsed": 0,
    }
    # Only the production loader has a shard on disk to index; an injected loader is read as given.
    use_index = close_index_enabled() and loader is read_quote_rows_for_events
    if use_index:
        stats["shards_indexed"] = []
    shard_of: list[tuple[str, ...]] = []
    not_started: set[int] = set()
    in_play: set[int] = set()
    needed_by_date: dict[str, dict[tuple, datetime | None]] = {}
    # The markets (`_quote_market_group`) those keys belong to, so the same pass
    # also keeps every other selection's last pregame quote: no extra read.
    groups_by_date: dict[str, dict[tuple, datetime | None]] = {}
    for position, opening in enumerate(pending):
        shards = _candidate_shard_dates(opening.get("commence_time"))
        shard_of.append(shards)
        shard = shards[0] if shards else None
        kickoff = _parse_ts(opening.get("commence_time"))
        # AN OPENING RECORDED AFTER KICKOFF HAS NO PREGAME CLOSE, BY DEFINITION.
        # MEASURED on the 2026-09-20 report: every `quotes_no_pregame_quote`
        # row was one (nfl 3,322, wnba 1,604, mlb 105), and so were 1,153 nfl /
        # 1,168 wnba of `quotes_unchanged_since_open` -- live-board rows, named
        # as if the QUOTES were the gap. Named for what they are, and never
        # looked up. The opening's own clock decides, conservatively: 16 wnba
        # rows whose quote carried a LATER kickoff than the opening did would
        # otherwise have taken a pregame close for a bet the board made in play.
        # (compute_clv_for_date labels these before any source; kept for
        # direct callers of this function.)
        if _opened_in_play(opening):
            in_play.add(position)
            stats["opened_in_play"] += 1
            continue
        if shard and kickoff is not None and kickoff > cutoff:
            not_started.add(position)
            stats["not_started"] += 1
            continue
        group = _quote_market_group(_opening_quote_key(opening))
        for candidate in shards:
            needed_by_date.setdefault(candidate, {})[_opening_quote_key(opening)] = _parse_ts(
                opening.get("commence_time")
            )
            if group is not None:
                groups_by_date.setdefault(candidate, {})[group] = _parse_ts(opening.get("commence_time"))

    best: dict[tuple, dict[str, tuple[datetime, float, datetime, str, str]]] = {}
    # group -> book -> selection -> (last pregame stamp, price), across shards.
    siblings: dict[tuple, dict[str, dict[str, tuple[datetime, float]]]] = {}
    seen: set[tuple] = set()
    failed: set[str] = set()
    for shard in sorted(needed_by_date):
        needed = needed_by_date[shard]
        groups = groups_by_date.get(shard) or {}
        events = frozenset(key[0] for key in needed if key[0])
        shard_best: dict[tuple, dict[str, tuple[datetime, float, datetime, str, str]]] = {}
        shard_siblings: dict[tuple, dict[str, dict[str, tuple[datetime, float]]]] = {}
        shard_seen: set[tuple] = set()
        parsed = 0
        try:
            if use_index and _close_index_eligible(shard, cutoff):
                index = _close_index_for(sport, shard)
                if index is None:
                    stats["shards_absent"].append(shard)
                    continue
                shard_best, shard_siblings, shard_seen = _apply_close_index(index, shard, needed, groups, events)
                stats["shards_indexed"].append(shard)
                rows = ()
            else:
                rows = loader(sport, shard, events)
                if rows is None:
                    stats["shards_absent"].append(shard)
                    continue
            for row in rows:
                parsed += 1
                if not isinstance(row, Mapping):
                    continue
                key = _row_quote_key(row)
                wanted = key in needed
                group = _quote_market_group(key) if groups else None
                in_group = group is not None and group in groups
                if not wanted and not in_group:
                    continue
                book = str(row.get("bookmaker") or "").strip().lower()
                price = _as_float(row.get("price"))
                if not book or price is None:
                    continue
                commence = _parse_ts(row.get("commence_time")) or (
                    needed[key] if wanted else groups[group]
                )
                # OUR clock, not the book's: a price we only saw after kickoff
                # is not a close however early the book says it moved.
                stamp = _parse_ts(row.get("captured_at")) or _parse_ts(row.get("snapshot_ts"))
                if commence is None or stamp is None:
                    continue
                if in_group and stamp < commence:
                    by_selection = shard_siblings.setdefault(group, {}).setdefault(book, {})
                    held = by_selection.get(key[3])
                    if held is None or stamp > held[0]:
                        by_selection[key[3]] = (stamp, price)
                if not wanted:
                    continue
                shard_seen.add(key)
                if stamp >= commence:
                    continue
                slot = shard_best.setdefault(key, {})
                previous = slot.get(book)
                if previous is None or stamp > previous[0]:
                    slot[book] = (stamp, price, commence, quote_key(row), shard)
        except Exception as exc:
            # A partial read is discarded whole, never used: see _iter_quote_rows.
            stats["shards_failed"][shard] = f"{type(exc).__name__}: {exc}"
            failed.add(shard)
            continue
        finally:
            stats["rows_parsed"] += parsed
        stats["shards_read"].append(shard)
        # MERGED, not replaced: one key can now be in two shards, and the close
        # is the latest pregame change across both.
        for key, books in shard_best.items():
            slot = best.setdefault(key, {})
            for book, entry in books.items():
                if book not in slot or entry[0] > slot[book][0]:
                    slot[book] = entry
        for group, books in shard_siblings.items():
            for book, by_selection in books.items():
                slot = siblings.setdefault(group, {}).setdefault(book, {})
                for selection, entry in by_selection.items():
                    if selection not in slot or entry[0] > slot[selection][0]:
                        slot[selection] = entry
        seen.update(shard_seen)

    resolved_rows: list[dict[str, Any]] = []
    for position, (opening, shards) in enumerate(zip(pending, shard_of)):
        if position in in_play:
            resolved = {"close_price": None, "unresolved_reason": "opened_in_play"}
        elif position in not_started:
            resolved = {"close_price": None, "unresolved_reason": "not_started"}
        elif not shards:
            resolved = {"close_price": None, "unresolved_reason": "quotes_no_kickoff_time"}
        elif any(shard in failed for shard in shards):
            # Either shard could hold the latest price; a partial view is refused.
            resolved = {"close_price": None, "unresolved_reason": "quotes_read_error"}
        elif all(shard in stats["shards_absent"] for shard in shards):
            resolved = {"close_price": None, "unresolved_reason": "quotes_shard_absent"}
        else:
            key = _opening_quote_key(opening)
            group = _quote_market_group(key)
            resolved = _resolve_from_quotes(
                opening,
                best.get(key),
                seen=key in seen,
                siblings=None if group is None else siblings.get(group, {}),
                sport=sport,
            )
        resolved_rows.append(resolved)

    if state_reader is not None:
        _confirm_unchanged_closes(pending, shard_of, resolved_rows, sport, state_reader, stats)
    for resolved in resolved_rows:
        resolved.pop("_quote_state_key", None)
        resolved.pop("_quote_commence", None)
        resolved.pop("_quote_shard", None)
        if resolved.get("close_price") is not None:
            stats["resolved"] += 1
    stats["seconds"] = round(time.perf_counter() - started, 3)
    return resolved_rows, stats


def _confirm_unchanged_closes(
    pending: list[Mapping[str, Any]],
    shard_of: list[tuple[str, ...]],
    resolved_rows: list[dict[str, Any]],
    sport: str,
    state_reader: QuoteStateReader,
    stats: dict[str, Any],
) -> None:
    """Rescue a close whose last CHANGE predates the opening, when we SAW it after.

    The change log alone cannot tell "the price did not move after we opened"
    from "the book pulled the market and we stopped seeing it", so such a close
    is refused (`quotes_unchanged_since_open`). MEASURED on the 2026-09-20 report
    that refusal held 2,040 nfl / 581 wnba / 667 mlb PREGAME openings -- the flat
    markets specifically, which left every average computed without its zeros.

    The sidecar settles it: `last_seen` moves on every poll that sees the same
    price. If the sidecar's latest price for that key IS the close and it was
    seen after the opening, the price was demonstrably still on offer then, and
    the close stands -- observed at `last_seen`, or at kickoff when we kept
    seeing it through the start. Anything else stays refused: a later price
    means the value we would confirm is not the one on record, and a last
    sighting before the opening is the pulled-market case itself.
    """
    candidates: dict[str, list[int]] = {}
    for position, resolved in enumerate(resolved_rows):
        if resolved.get("close_price") is None or not resolved.get("_quote_state_key"):
            continue
        open_at = _parse_ts(pending[position].get("captured_at"))
        close_at = _parse_ts(resolved.get("close_captured_at"))
        if open_at is None or close_at is None or close_at > open_at:
            continue
        # The sidecar of the shard the close CAME FROM -- with two candidate
        # shards per kickoff, the opening's own date is not necessarily it.
        shard = resolved.get("_quote_shard")
        if shard:
            candidates.setdefault(shard, []).append(position)

    for shard, positions in sorted(candidates.items()):
        keys = frozenset(resolved_rows[p]["_quote_state_key"] for p in positions)
        try:
            state = state_reader(sport, shard, keys)
        except Exception as exc:
            stats.setdefault("state_failed", {})[shard] = f"{type(exc).__name__}: {exc}"
            continue
        if not state:
            continue
        for position in positions:
            resolved = resolved_rows[position]
            entry = state.get(resolved["_quote_state_key"])
            if entry is None:
                continue
            latest_price, last_seen_raw = entry
            last_seen = _parse_ts(last_seen_raw)
            open_at = _parse_ts(pending[position].get("captured_at"))
            commence = resolved.get("_quote_commence")
            if (
                last_seen is None
                or open_at is None
                or commence is None
                or _as_float(latest_price) != resolved.get("close_price")
                or last_seen <= open_at
            ):
                continue
            observed = min(last_seen, commence)
            resolved.update(
                close_captured_at=observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
                close_age_seconds=round((commence - observed).total_seconds(), 1),
                close_confirmed_at=last_seen_raw,
                close_price_field="book_quote_price_confirmed_last_seen",
            )
            stats["confirmed_by_last_seen"] += 1


# THE SAME-BOOK ALTERNATE INDEX (todo #872, lane layer2-board-slate-cost). The
# "prefer a genuine same-book pair" scan in `compute_clv_for_date` walks EVERY
# odds-history market key, re-parsing each, for every started game-line opening
# whose own key found no close: O(openings x markets). Measured 2026-11-28 on the
# fleet: ~65 s of a Saturday board build's p50 (Mon ~10 s), 4,993,380 key parses
# for one straggler soccer date in which 0 openings ever matched. The index below
# yields the SAME candidates in the SAME order (markets order, first match wins),
# parsed by the scan's own expressions and NOT filtered on an `event_id=` prefix
# (the scan is not). Absent = off = the shipped scan, verbatim. Switching it on
# moves the board build's cadence, so it is a betting change (a window).
SAME_BOOK_INDEX_ENV = "SYNDICATE_CLV_SAME_BOOK_INDEX"
_TRUTHY = frozenset({"1", "true", "yes", "on"})


def same_book_index_enabled() -> bool:
    return str(os.environ.get(SAME_BOOK_INDEX_ENV) or "").strip().lower() in _TRUTHY


def _same_book_alternate_index(
    markets: Mapping[str, Any],
) -> dict[tuple[str, str, str], list[tuple[str, Mapping[str, Any]]]]:
    """(event_id, market, segment) -> [(bookmaker, state)], in `markets` order."""
    index: dict[tuple[str, str, str], list[tuple[str, Mapping[str, Any]]]] = {}
    for market_key, alternate in markets.items():
        if not isinstance(alternate, Mapping):
            continue
        parts = dict(
            part.split("=", 1) for part in str(market_key).split("|") if "=" in part
        )
        entry_key = (
            str(parts.get("event_id") or "").strip(),
            str(parts.get("market") or "").strip().lower(),
            _key_segment(parts.get("segment")),
        )
        book = str(parts.get("bookmaker") or "").strip().lower()
        index.setdefault(entry_key, []).append((book, alternate))
    return index


def compute_clv_for_date(
    date: str,
    sport: str,
    *,
    root: Any = None,
    history_payload: Mapping[str, Any] | None = None,
    quote_rows: QuoteRowsLoader | None = None,
    now: datetime | None = None,
    quote_state: QuoteStateReader | None = None,
) -> dict[str, Any]:
    """Pair every recorded opening for `sport` on `date` with its close.

    Odds history first; the per-book quote log for any market history lacks.
    A caller that injects `history_payload` has chosen its close source, so the
    quote log is consulted only if it also injects `quote_rows` -- a result that
    depended on whatever shards happen to sit on this machine's disk would not
    be the result the caller asked for. `now` is the instant a game counts as
    started (the quote log only closes games that have); tests pin it.
    """
    from syndicate.features.shared.clv_opening_ledger import FAIR_PROVENANCE_FIELDS, load_openings

    openings = [
        record
        for record in load_openings(date, root=root)
        if str(record.get("sport") or "").strip().lower() == str(sport).strip().lower()
    ]

    markets: Mapping[str, Any] = {}
    if history_payload is not None:
        candidate = history_payload.get("markets")
        markets = candidate if isinstance(candidate, Mapping) else {}
    else:
        try:
            from syndicate.features.shared.odds_control_plane import (
                load_odds_history_payload_for_sport,
            )

            payload = load_odds_history_payload_for_sport(sport, date)
            candidate = (payload or {}).get("markets") if isinstance(payload, Mapping) else None
            markets = candidate if isinstance(candidate, Mapping) else {}
        except Exception as exc:  # pragma: no cover - environment dependent
            return {
                "date": date,
                "sport": sport,
                "rows": [],
                "openings": len(openings),
                "error": f"{type(exc).__name__}: {exc}",
            }

    # SAME-EVENT, SAME-MARKET, DIFFERENT BOOK -- an index for the fallback below.
    #
    # MEASURED 2026-08-14 on 78 real mlb openings: all 28 props matched, and all
    # 50 misses were game markets. 32 of those 50 were `spreads`/`totals`/`h2h`
    # where the MARKET was in history but OUR BOOK was not -- because the board
    # publishes the BEST price, which is routinely `polymarket`, `prophetx` or
    # `betfair_ex`, while odds history tracks a handful of mainstream books.
    #
    # Discarding those would throw away 41% of the openings for a reason that
    # has nothing to do with the bet. Taking another book's close is a real CLV
    # signal -- it is what the MARKET did -- but it is not a same-book
    # comparison, so it is labelled exactly like the prop case rather than
    # blended in. The remaining 18 misses are market families absent from
    # history entirely (`h2h_lay`, `totals_alt`, `h2h_3_way`, `spreads_alt`);
    # those are a capture-side gap and stay unresolved by name.
    #
    # SEGMENT IS IN THIS INDEX'S KEY TOO. It is the second of the three
    # segment-blind lookups in this function, and it is not theoretical: 1 of
    # the 19 contaminated rows measured on 2026-09-08 came through here rather
    # than the primary key, so fixing only `_history_key` would have left a
    # `different_book_close` route open for exactly the same bets.
    by_event_market: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for market_key, state in markets.items():
        if not isinstance(state, Mapping) or not str(market_key).startswith("event_id="):
            continue
        parts = dict(
            part.split("=", 1) for part in str(market_key).split("|") if "=" in part
        )
        event_id = str(parts.get("event_id") or "").strip()
        market_name = str(parts.get("market") or "").strip().lower()
        segment_name = _key_segment(parts.get("segment"))
        if event_id and market_name:
            by_event_market.setdefault((event_id, market_name, segment_name), []).append(state)

    rows: list[dict[str, Any]] = []
    unresolved: dict[str, int] = {}
    # PER-KEY, not just counted. The counts alone say HOW MANY openings failed
    # and never WHICH, so a caller holding a specific opening -- a placed bet,
    # say -- can only report "no close" and not why. `order_clv` hit exactly
    # that: 35 of 39 orders unresolved under one flat name, while the reason for
    # each was known here and thrown away. Same list, keyed.
    unresolved_rows: list[dict[str, Any]] = []
    by_source: dict[str, int] = {}

    def _unresolve(opening: Mapping[str, Any], reason: str) -> None:
        unresolved[reason] = unresolved.get(reason, 0) + 1
        unresolved_rows.append(
            {
                "key": opening.get("key"),
                "sport": opening.get("sport"),
                "market": opening.get("market"),
                "bookmaker": opening.get("bookmaker"),
                "reason": reason,
            }
        )
    # TWO PASSES: history for every opening, then ONE quote-log read per
    # kickoff date for whatever history could not place -- a shard is up to
    # 186 MB, so it is streamed once for all of them, never once per opening.
    resolutions: list[tuple[Mapping[str, Any], str | None, dict[str, Any]]] = []
    cutoff = now or datetime.now(timezone.utc)
    same_book_on = same_book_index_enabled()
    same_book_index: dict[tuple[str, str, str], list[tuple[str, Mapping[str, Any]]]] | None = None
    same_book_entries = 0
    same_book_seconds = 0.0
    for opening in openings:
        key = _history_key(opening)
        # BEFORE ANY SOURCE IS ASKED. A bet the live board recorded after kickoff
        # has no pregame close, and every source then fails on it under a name
        # that points at the SOURCE. MEASURED on mlb 2026-09-20: 1,397 history
        # refusals were in-play openings -- 387 `close_precedes_open`, 576
        # `line_mismatch`, 434 `no_pregame_observation` -- against ZERO in-play
        # openings among the 4,947 history resolved, so this relabels failures
        # and cannot remove a close.
        if _opened_in_play(opening):
            resolutions.append((opening, key, {"close_price": None, "unresolved_reason": "opened_in_play"}))
            continue
        # NOR DOES A GAME THAT HAS NOT KICKED OFF. Its "last observation before
        # kickoff" is simply the latest price, and every source would hand it
        # back as a close. MEASURED 2026-09-21: an mlb report read at ~15:40Z
        # counted 1,039 resolved rows for games that started from ~17:00Z --
        # provisional prices that fed a forward-CLV verdict as if they were
        # closes. One rule for every source, decided here.
        kickoff = _parse_ts(opening.get("commence_time"))
        if kickoff is not None and kickoff > cutoff:
            resolutions.append((opening, key, {"close_price": None, "unresolved_reason": "not_started"}))
            continue
        state = markets.get(key) if key else None
        resolved = resolve_close(opening, state if isinstance(state, Mapping) else None)

        if (
            resolved.get("close_price") is None
            and not str(opening.get("player_name") or "").strip()
            and str(opening.get("event_id") or "").strip()
        ):
            event_key = (
                str(opening.get("event_id")).strip(),
                str(opening.get("market") or "").strip().lower(),
                _key_segment(opening.get("segment")),
            )
            # PREFER A GENUINE SAME-BOOK PAIR BEFORE FALLING BACK.
            #
            # The opening now carries OUR price at every book that quoted the
            # side, so when the best book's close is missing we can still make
            # an UNBIASED comparison: take our price at some book history did
            # record, against that same book's close. That is the only pairing
            # free of the best-of-N selection effect, and it is why
            # `book_prices` is recorded at all.
            #
            # Tried before the different-book fallback, deliberately: falling
            # back first would produce a number, and a biased number that looks
            # fine is worse than an honest gap.
            book_prices = opening.get("book_prices")
            if isinstance(book_prices, Mapping) and book_prices and same_book_on:
                same_book_entries += 1
                loop_started = time.perf_counter()
                if same_book_index is None:
                    same_book_index = _same_book_alternate_index(markets)
                for book, alternate in same_book_index.get(event_key, ()):
                    our_price = book_prices.get(book)
                    if our_price is None:
                        continue
                    candidate = resolve_close(opening, alternate)
                    if candidate.get("close_price") is None:
                        continue
                    candidate["close_book_scope"] = "same_book"
                    candidate["matched_bookmaker"] = book
                    candidate["open_price_override"] = our_price
                    resolved = candidate
                    break
                same_book_seconds += time.perf_counter() - loop_started
            elif isinstance(book_prices, Mapping) and book_prices:
                same_book_entries += 1
                loop_started = time.perf_counter()
                for market_key, alternate in markets.items():
                    if not isinstance(alternate, Mapping):
                        continue
                    parts = dict(
                        part.split("=", 1) for part in str(market_key).split("|") if "=" in part
                    )
                    if (
                        str(parts.get("event_id") or "").strip() != event_key[0]
                        or str(parts.get("market") or "").strip().lower() != event_key[1]
                        # The third segment-blind lookup. Same event, same
                        # market, another book -- and, without this, any
                        # segment. A same-book pairing across segments is still
                        # the wrong bet; it is only unbiased about the BOOK.
                        or _key_segment(parts.get("segment")) != event_key[2]
                    ):
                        continue
                    book = str(parts.get("bookmaker") or "").strip().lower()
                    our_price = book_prices.get(book)
                    if our_price is None:
                        continue
                    candidate = resolve_close(opening, alternate)
                    if candidate.get("close_price") is None:
                        continue
                    candidate["close_book_scope"] = "same_book"
                    candidate["matched_bookmaker"] = book
                    candidate["open_price_override"] = our_price
                    resolved = candidate
                    break
                same_book_seconds += time.perf_counter() - loop_started

        if (
            resolved.get("close_price") is None
            and not str(opening.get("player_name") or "").strip()
            and str(opening.get("event_id") or "").strip()
        ):
            event_key = (
                str(opening.get("event_id")).strip(),
                str(opening.get("market") or "").strip().lower(),
                _key_segment(opening.get("segment")),
            )
            for alternate in by_event_market.get(event_key, []):
                if alternate is state:
                    continue
                candidate = resolve_close(opening, alternate)
                if candidate.get("close_price") is not None:
                    candidate["close_book_scope"] = "different_book_close"
                    resolved = candidate
                    break

        resolutions.append((opening, key, resolved))

    loader = quote_rows
    state_reader = quote_state
    if loader is None and history_payload is None:
        loader = read_quote_rows_for_events
        state_reader = state_reader or read_quote_state_for_keys
    pending_at = [
        index
        for index, (opening, key, resolved) in enumerate(resolutions)
        if key is not None and _wants_quote_close(opening, resolved)
    ]
    quotes_fallback: dict[str, Any]
    if loader is None:
        quotes_fallback = {"skipped": "history_payload_injected", "attempted": 0, "resolved": 0}
    elif not pending_at:
        quotes_fallback = {"attempted": 0, "resolved": 0}
    else:
        quote_resolved, quotes_fallback = _quote_closes_for_openings(
            [resolutions[index][0] for index in pending_at], sport, loader, now=now,
            state_reader=state_reader,
        )
        # How many closes the quote log took FROM history, by what history had
        # given: a refusal, a biased close, or a same-book pair at another book.
        replaced: dict[str, int] = {}
        for index, quote in zip(pending_at, quote_resolved):
            opening, key, history = resolutions[index]
            chosen = _quote_close_choice(opening, history, quote)
            if chosen is quote and history.get("unresolved_reason") not in _QUOTE_FALLBACK_REASONS:
                was = (
                    "refused" if history.get("close_price") is None
                    else str(history.get("close_book_scope") or "none")
                    if _close_rank(opening, history) == 0 else "same_book_other_book"
                )
                replaced[was] = replaced.get(was, 0) + 1
            resolutions[index] = (opening, key, chosen)
        quotes_fallback["replaced_history"] = dict(sorted(replaced.items()))

    for opening, key, resolved in resolutions:
        if key is None:
            resolved["unresolved_reason"] = "unkeyable_opening"
        reason = resolved.get("unresolved_reason")
        # A SEGMENT BET WHOSE KEY IS NOT IN THE STORE IS NOT A CAPTURE GAP, and
        # lumping it under `no_market_in_history` with 1,567 genuine ones would
        # hide the entire coverage cost of this fix behind a bucket that was
        # already large. Named separately so it is countable and actionable: the
        # action is to make `_odds_history_market_key` emit a `segment=` part.
        #
        # ONLY that one reason is renamed. A segment opening that DID find its
        # market and then failed on the line, the clock or a missing pregame
        # observation has failed for that reason and must keep saying so --
        # relabelling every segment failure would turn this counter into a
        # segment census and destroy four real diagnoses to build one.
        if reason == "no_market_in_history" and _key_segment(opening.get("segment")):
            reason = "segment_absent_from_history"
            resolved["unresolved_reason"] = reason
        if reason:
            _unresolve(opening, reason)
            continue
        # When a same-book pair was found, CLV must use OUR price at THAT book,
        # not the best-book headline price -- otherwise the comparison is
        # same-book in name only and carries the same bias it exists to remove.
        # A CLOSE THAT PRECEDES THE OPENING IS NOT A CLOSE.
        #
        # Nothing enforced the arrow of time here, and the pairing looks
        # perfectly well-formed without it: same event, same market, same book,
        # same line, a real price at each end. MEASURED 2026-08-14 — on the
        # first same-book run **25 of 25 rows had a close captured BEFORE the
        # opening** (openings at 00:46:53Z against "closes" from 22:12–23:16 the
        # evening before), producing a confident-looking `avg_clv_pct = -5.215`
        # that was pure subtraction of unrelated instants. Two of those rows
        # were `spreads home -1.5` moving -122 -> +162 and -238 -> +135, which
        # is what prompted the check: a spread does not move 28 probability
        # points.
        #
        # This is a PRODUCTION condition, not only a backfill artifact: it fires
        # whenever a market is first published later than the last pregame
        # observation of it. Refused by name rather than clamped to zero —
        # "no valid close" and "the price did not move" are different facts and
        # must not share a number.
        open_at = _parse_ts(opening.get("captured_at"))
        close_at = _parse_ts(resolved.get("close_captured_at"))
        if open_at and close_at and close_at <= open_at:
            # ON A QUOTE-LOG CLOSE THIS MEANS SOMETHING ELSE, so it is named apart.
            # The log records CHANGES: a last change before the opening says the
            # price never moved after we opened -- or that the book pulled the
            # market and we stopped seeing it. The log cannot tell those apart,
            # so the row is still refused; but lumped in with history's
            # "observed before the opening", the refusal would hide that it drops
            # the FLAT markets specifically (13% of wnba 09-21, measured).
            if resolved.get("close_source") == BOOK_QUOTES_CLOSE_SOURCE:
                _unresolve(opening, "quotes_unchanged_since_open")
            else:
                _unresolve(opening, "close_precedes_open")
            continue

        open_price = resolved.get("open_price_override")
        if open_price is None:
            open_price = opening.get("price")
        clv = clv_pct_from_prices(open_price, resolved.get("close_price"))
        if clv is None:
            _unresolve(opening, "clv_uncomputable")
            continue
        source = str(resolved.get("close_source") or "unknown")
        by_source[source] = by_source.get(source, 0) + 1
        row = (
            {
                "key": opening.get("key"),
                "sport": opening.get("sport"),
                "market": opening.get("market"),
                "side": opening.get("side"),
                "player_name": opening.get("player_name"),
                "line": opening.get("line"),
                "bookmaker": opening.get("bookmaker"),
                "open_price": open_price,
                "open_price_best_book": opening.get("price"),
                "matched_bookmaker": resolved.get("matched_bookmaker") or opening.get("bookmaker"),
                "open_captured_at": opening.get("captured_at"),
                "close_price": resolved.get("close_price"),
                "close_source": resolved.get("close_source"),
                # Present when the entity-scoped stamp was refused for this
                # side and the side-aware fallback was used instead.
                "stamped_close_skipped": resolved.get("stamped_close_skipped"),
                "close_captured_at": resolved.get("close_captured_at"),
                "close_age_seconds": resolved.get("close_age_seconds"),
                "close_book_scope": resolved.get("close_book_scope"),
                "clv_pct": clv,
                "beat_close": clv > 0,
                # Carried through so CLV can be split by whether a model had a
                # view -- §4's open question, and the reason to measure at all.
                "model_edge_pct": opening.get("model_edge_pct"),
                "ev_pct": opening.get("ev_pct"),
                # Fair-price provenance, carried from the OPENING (the stamp at
                # the instant we chose, not whatever the board says now) so
                # the reading splits by anchor tier and book exactly (P1d).
                # None on openings recorded before the stamps existed.
                **{field: opening.get(field) for field in FAIR_PROVENANCE_FIELDS},
            }
        )
        # Only on quote-log rows, so a history-resolved row is byte-identical
        # to what it was before that source existed.
        if resolved.get("close_bookmaker"):
            row["close_bookmaker"] = resolved["close_bookmaker"]
        if resolved.get("close_confirmed_at"):
            row["close_confirmed_at"] = resolved["close_confirmed_at"]
        # The close's own spread (QUOTE_FAIR_FIELDS): present, possibly None, on
        # every quote-log row; absent on a history row, as above.
        for field in QUOTE_FAIR_FIELDS:
            if field in resolved:
                row[field] = resolved[field]
        rows.append(row)

    resolved_count = len(rows)

    # THE HEADLINE NUMBER IS SAME-BOOK ONLY, AND IT IS USUALLY None. THAT IS
    # CORRECT, NOT A BUG.
    #
    # The board publishes the BEST price across books by construction. Pairing
    # that opening with a close from SOME OTHER book compares a best-of-N draw
    # against a single draw, which is biased upward no matter how good or bad
    # the bet was. Measured on 150 real openings 2026-08-14:
    #
    #     scope                  n    avg_clv    beat_close
    #     different_book_close   32    +6.206      29/32  (91%)
    #     book_agnostic_close    27    +2.716      18/27  (67%)
    #     same_book               0        --         --
    #
    # A +6.2-point average with a 91% beat rate is not skill, it is the
    # selection effect. Publishing it as "our CLV" would be the most flattering
    # wrong number this repo could produce, and CLV is meant to be the honest
    # instrument that outcome-ROI is not (`#211`).
    #
    # So `avg_clv_pct` counts ONLY same-book rows, and the biased scopes are
    # reported beside it under their own names, never blended in. Today that
    # makes the headline None on real data -- the truthful answer to "what is
    # our CLV" is currently "not yet measurable without book bias".
    # THE SECOND WAY THIS NUMBER GOES WRONG, and it is not the book scope.
    #
    # `close_age_seconds` is `(commence - stamp)`, so a NEGATIVE value means the
    # "close" was observed AFTER first pitch -- an in-play price, not a close.
    # An in-play moneyline reprices on the game state, not on the market's
    # pregame view, so differencing it against an opening is not CLV at all.
    #
    # MEASURED on mlb 2026-08-15: **37 of 172 same-book rows (21.5%) were
    # post-commence, and they carried 60% of the entire loss.** The worst four
    # were one event -- opened `-186`, "closed" `+168` stamped 86 minutes into
    # the game, which is a team going behind early. Excluding them moved the
    # headline from `-0.672` to `-0.346` and reversed the book attribution
    # entirely: FanDuel h2h `-0.616` vs DraftKings h2h `-1.378`, the opposite of
    # what the contaminated numbers said.
    #
    # The docstring above already promised "a caller that wants only gold data
    # can filter on them" -- the headline IS that caller, and it was not
    # filtering. Same treatment as the book scopes: excluded from the headline,
    # reported beside it under its own name, never silently dropped.
    #
    # UNKNOWN TIMING DOES NOT COUNT AS PREGAME. A missing `close_age_seconds`
    # means we cannot tell which side of first pitch the close came from, and a
    # guard that maps absent onto its permissive branch is how this class of bug
    # survives -- so it gets its own bucket rather than the benefit of the doubt.
    def _close_timing(row: Mapping[str, Any]) -> str:
        age = row.get("close_age_seconds")
        if not isinstance(age, (int, float)):
            return "unknown"
        return "pregame" if age >= 0 else "in_play"

    for row in rows:
        row["close_timing"] = _close_timing(row)

    same_book_all = [row for row in rows if row.get("close_book_scope") == "same_book"]
    same_book = [row for row in same_book_all if row.get("close_timing") == "pregame"]
    biased = [row for row in rows if row.get("close_book_scope") != "same_book"]

    def _stats(subset: list[dict[str, Any]]) -> dict[str, Any]:
        if not subset:
            return {"n": 0, "avg_clv_pct": None, "beat_close_count": 0, "beat_close_rate": None}
        beat_n = sum(1 for row in subset if row["beat_close"])
        return {
            "n": len(subset),
            "avg_clv_pct": round(sum(row["clv_pct"] for row in subset) / len(subset), 4),
            "beat_close_count": beat_n,
            "beat_close_rate": round(beat_n / len(subset), 4),
        }

    _skipped_counts: dict[str, int] = {}
    for row in rows:
        reason = row.get("stamped_close_skipped")
        if reason:
            _skipped_counts[str(reason)] = _skipped_counts.get(str(reason), 0) + 1

    by_scope: dict[str, dict[str, Any]] = {}
    for scope in sorted({str(row.get("close_book_scope")) for row in rows}):
        by_scope[scope] = _stats([row for row in rows if row.get("close_book_scope") == scope])

    # Over same-book rows only, so the timing split is not itself confounded by
    # book bias -- the whole point is to compare like with like.
    by_timing: dict[str, dict[str, Any]] = {}
    for timing in ("pregame", "in_play", "unknown"):
        subset = [row for row in same_book_all if row.get("close_timing") == timing]
        if subset:
            by_timing[timing] = _stats(subset)

    headline = _stats(same_book)
    report = {
        "date": str(date),
        "sport": str(sport),
        "openings": len(openings),
        "resolved": resolved_count,
        "unresolved_reasons": unresolved,
        # THE SEGMENT SPLIT OF THE INPUT, so the coverage this key costs is a
        # RATE and not a bare count. `segment_absent_from_history` in
        # `unresolved_reasons` has no meaning without its denominator.
        "openings_by_segment": {
            segment: count
            for segment, count in sorted(
                _count_by(openings, lambda row: _key_segment(row.get("segment")) or "full").items()
            )
        },
        # `_key_segment` maps an ABSENT segment onto full game, matching what
        # `_odds_history_market_key` does with a missing field. That is the one
        # permissive step in this key, so it is counted rather than assumed:
        # **zero** across 47,954 production openings on 2026-09-06..09-08, and
        # a non-zero here means unlabelled rows are taking full-game closes.
        "openings_without_segment": sum(
            1 for row in openings if not str(row.get("segment") or "").strip()
        ),
        # The same failures, keyed, so a caller holding one opening can say WHY
        # rather than only that it failed.
        "unresolved_rows": unresolved_rows,
        "by_close_source": by_source,
        # Same-book only. None means no unbiased comparison was available.
        "avg_clv_pct": headline["avg_clv_pct"],
        "beat_close_count": headline["beat_close_count"],
        "beat_close_rate": headline["beat_close_rate"],
        "same_book_n": headline["n"],
        "book_biased_n": len(biased),
        "by_book_scope": by_scope,
        # Stated so a reader can see what the headline dropped and why, rather
        # than wondering why `same_book_n` is smaller than the same_book row
        # count they can see in `rows`.
        "same_book_all_n": len(same_book_all),
        "in_play_excluded_n": sum(
            1 for row in same_book_all if row.get("close_timing") == "in_play"
        ),
        "unknown_timing_excluded_n": sum(
            1 for row in same_book_all if row.get("close_timing") == "unknown"
        ),
        "by_close_timing": by_timing,
        # How often the entity-scoped stamp was refused for this row's side.
        # Expected to be LARGE and that is the fix working: before this, every
        # away-side opening on a stamped market was silently differenced against
        # the home team's closing price.
        "stamped_close_skipped": _skipped_counts,
        # The quote-log fallback's own account: how many openings history could
        # not place, how many the quote log did, and which shards it read.
        "book_quotes_fallback": quotes_fallback,
        "bias_note": (
            "avg_clv_pct counts same_book rows whose close was observed BEFORE "
            "first pitch. The opening is a best-of-N book price, so pairing it "
            "with another book's close is biased upward; and a close stamped "
            "after commence is an in-play price repricing on the game state, "
            "which is not CLV. Both are reported beside the headline, never in it."
        ),
        "rows": rows,
    }
    print(
        "[clv_join] CLV date=%s sport=%s openings=%d resolved=%d same_book=%d "
        "avg_clv_pct=%s beat_close=%s/%s book_biased=%d in_play_excluded=%d "
        "unknown_timing_excluded=%d by_scope=%s by_timing=%s unresolved=%s"
        % (date, sport, len(openings), resolved_count, headline["n"],
           headline["avg_clv_pct"], headline["beat_close_count"], headline["n"],
           len(biased), report["in_play_excluded_n"],
           report["unknown_timing_excluded_n"], by_scope, by_timing, unresolved),
        flush=True,
    )
    # The scan's cost, in both modes, never a report key: off it is the baseline
    # (work ~ entries x markets); on it is the reachability marker.
    print(
        "[clv_join] CLV_SAME_BOOK date=%s sport=%s mode=%s entries=%d markets=%d seconds=%.3f"
        % (date, sport, "on" if same_book_on else "off", same_book_entries,
           len(markets), same_book_seconds),
        flush=True,
    )
    print(
        "[clv_join] CLV_QUOTES_FALLBACK date=%s sport=%s attempted=%s resolved=%s not_started=%s opened_in_play=%s confirmed_by_last_seen=%s "
        "replaced_history=%s shards_read=%s shards_absent=%s shards_failed=%s rows_parsed=%s seconds=%s skipped=%s"
        % (date, sport, quotes_fallback.get("attempted"), quotes_fallback.get("resolved"),
           quotes_fallback.get("not_started"), quotes_fallback.get("opened_in_play"),
           quotes_fallback.get("confirmed_by_last_seen"), quotes_fallback.get("replaced_history"),
           quotes_fallback.get("shards_read"), quotes_fallback.get("shards_absent"),
           quotes_fallback.get("shards_failed"), quotes_fallback.get("rows_parsed"),
           quotes_fallback.get("seconds"), quotes_fallback.get("skipped")),
        flush=True,
    )
    return report
