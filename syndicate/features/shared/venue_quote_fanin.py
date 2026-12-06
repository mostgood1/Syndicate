"""Many odds sources in, one priced candidate out.

--------------------------------------------------------------------------
WHY THIS EXISTS — THE MEASUREMENT, 2026-08-24
--------------------------------------------------------------------------

The board carried 235 rows and every one was soccer, while ten MLB games and
two WNBA games sat on the board contract with markets and predictions
attached. Nothing was broken in the venues and nothing was broken in the model.
The candidates were thrown out for AGE:

    FILTER_CANDIDATES sport=all in=255 out=144
      rejected={"edge_below_threshold": 36, "stale_beyond_sla": 75}

`recommendation_engine._candidate_freshness_ceiling_seconds` is
`_pregame_sweep_interval_seconds(sport) * 3`, and the sweep defaults are
`{"soccer": 8h}` over a `2h` fallback. So the ceiling is **6h for mlb and wnba,
24h for soccer** — and the board's odds were **13.9 hours old**. Soccer cleared
its ceiling with ten hours to spare. MLB and WNBA missed theirs by eight.

One number decides that gate: `candidate["last_updated"]`
(`recommendation_engine.py:151`). Everything in this module exists to put a
FRESH, ATTRIBUTED price behind that field.

--------------------------------------------------------------------------
WHAT THIS IS AND IS NOT
--------------------------------------------------------------------------

IS: the fan-in. Many sources -> normalized quotes -> one selection per bet,
with the source named on every row.

IS NOT: a venue client. It does not call venue APIs. Each source reads the
artifact that venue's own refresh already wrote, because a second independent
caller for one venue is a documented incident class in this repo (`#139/#144`
for MLB, `#148` for soccer — the same violation twice). If a source has no
artifact yet, that is a NAMED REFUSAL here, not a fetch.

--------------------------------------------------------------------------
FIVE RULES, EACH FROM A FAILURE THIS REPO HAS ALREADY PAID FOR
--------------------------------------------------------------------------

1. **A stale source never shadows a fresh one.** `odds_control_plane`'s own
   docstring records 2026-08-04: a stale copy won on path precedence and every
   MLB candidate silently got `history_points=0`. Selection here is by
   FRESHNESS FIRST, and precedence is only ever a tie-break.

2. **Absence, failure and staleness are three different answers.** A source
   that is switched off, a source that errored, and a source whose data is old
   need three different responses. They never share a rendering — see
   `SourceOutcome`.

3. **Zero rows is not success.** A source returning an empty list reports
   `no_rows`, distinctly from `ok`. The whole `sporting=0` / `games=0` family
   of misreadings this week came from a zero that looked like a working feed.

4. **Every quote carries its source and its age.** `price_source` already
   exists on venue-scoped rows for exactly this reason. A blended price with no
   attribution cannot be debugged, and cannot be checked against the ceiling
   that rejected it.

5. **The unit is declared per source, never inferred.** Kalshi quotes dollars
   -as-probability; Polymarket US quotes probability; OddsAPI quotes American.
   Kalshi's first live run corrected a 100x price error that came from assuming
   a unit. Each adapter names its own.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from syndicate.features.shared.market_segments import split_segment_market_key

__all__ = [
    "SOURCES",
    "SourceOutcome",
    "Quote",
    "collect_quotes",
    "select_quote",
    "stamp_candidate_freshness",
    "apply_venue_quotes",
    "source_enabled",
    "freshness_ceiling_seconds",
]


# The sources, in TIE-BREAK order only. Freshness beats this ordering every
# time (rule 1); this decides nothing unless two quotes are equally fresh.
# Named here once so "which venues feed the board" is one list, not a grep.
SOURCES: tuple[str, ...] = ("kalshi", "polymarket_us", "novig", "oddsapi", "oddsapi_props")

# Each source can be switched off without a deploy. OddsAPI is deliberately in
# this list: the user's requirement is that it be ONE INPUT AMONG VENUES that
# can be turned off and back on, not the spine everything else hangs from.
_ENABLE_ENV = "SYNDICATE_ODDS_SOURCE_{name}_ENABLED"

# Default-on for sources whose artifact already exists in production; default
# -off for ones that would otherwise report a refusal on every cycle and train
# readers to ignore the line.
_DEFAULT_ENABLED: dict[str, bool] = {
    "kalshi": True,
    "polymarket_us": True,
    "novig": False,      # see NOVIG_PUBLIC_TIER_REFUSAL
    "oddsapi": True,
    # The captured player-prop CSVs. Default-ON because the artifact already
    # exists in production and is written every pregame sweep -- the rule this
    # map states. Soccer only today; it refuses other sports BY NAME rather
    # than silently, so the line does not train readers to ignore it.
    "oddsapi_props": True,
}

# THE REFUSAL SHIPS INERT, AND IS TURNED ON BY A SECOND DEPLOY.
#
# `[user decision, 2026-09-06: "instrument first, fix second"]`. This commit
# MEASURES the defect and changes no price; the next flips this constant.
#
# The repo's own precedent is `#632`'s auto-trim ("DEFAULT OFF is deliberate: a
# production behaviour change ships inert and is turned on by env with a
# measurement, never by landing"), and the reason this is a CONSTANT rather
# than an env key is specific to this repo: an env key means either a
# `render.yaml` push -- which fires `blueprint_sync` and rewrites the WHOLE env
# block on live services, per CLAUDE.md -- or a live-API edit that leaves the
# blueprint drifted. A one-line constant needs a deploy, which is what was
# asked for, and leaves nothing behind.
#
# WHY MEASURE FIRST AT ALL. The denominator is unknown: this session's egress
# proxy denies `syndicate-an21.onrender.com`, so how many segment rows are
# venue-priced right now could not be read. A refusal whose coverage cost is
# unmeasured is a change nobody can size, and `deploys.md` would have nothing
# to record but an intention.
#
# --------------------------------------------------------------------------
# THE DENOMINATOR WAS MEASURED, AND THIS IS NOW True
# `[user decision, 2026-09-06: "measure the coverage cost and flip the flag"]`
# --------------------------------------------------------------------------
#
# The paragraph above says the cost could not be read FROM THAT SESSION. It was
# read from another one that reaches the host. Served payload,
# `/api/board/layer2-shortlist` for 2026-09-06, two samples 60s apart
# (19:00:20Z, 19:01:37Z), identical both times:
#
#     sport    rows   segment rows   would be refused
#     mlb       734             18                 17
#     ncaaf     270              8                  0
#     soccer    119              0                  0
#     TOTAL   1,124             26                 17
#
#     1.51% of all rows     65.4% of segment rows     venue: kalshi x17 (100%)
#     of the 17: DISPLAYABLE 0, SERVABLE 0
#
# A row counts as refusable when `venue_basis.venue` is set AND that venue also
# appears in `book_prices` -- it is actually WEARING a native venue price -- and
# its segment is not a `_FULL_GAME_TOKENS` spelling.
#
# **NOT ONE OF THE 17 IS DISPLAYABLE OR SERVABLE**, so on this slate the refusal
# removes no coverage a user can see or act on. It removes only prices for a
# different portion of the game, which is what this guard is for.
#
# THE CAVEAT, because that zero is the load-bearing number: those 17 read
# unservable because of the 45s staleness ceiling ("venue quote is 59s old
# against a 45s ceiling"), NOT because of segment logic. A fresher quote makes
# them servable. That is an argument FOR the refusal: the only thing keeping
# them off the board today is a timing accident.
#
# WHAT THIS SKIPS, STATED PLAINLY. The staged plan was "deploy 1 counts, deploy
# 2 flips". Deploy 1 never happened -- `e77be334` was deployed nowhere when this
# was flipped (refresh-worker `11a6a829`, web `2b3c1974`, content-checked). So
# `segment_mismatch_detected` has never produced a production number, and the
# table above stands in its place: it reads the SERVED PAYLOAD rather than an
# internal counter, which is the stronger substrate but is NOT the same
# instrument. On deploy, `segment_mismatch_detected` and `refusing=` remain the
# fields to read, and should land near 17 on a comparable MLB slate.
_SEGMENT_REFUSAL_ENABLED = True

# Novig's public CSV mirror is anonymized at the game/player/team level --
# `reportTicker`/`contractSeries` name a CATEGORY, never a specific bet
# (measured 2026-08-24, `f58905948`). So it cannot price a named bet no matter
# how fresh it is. This is a capability gap, NOT a failure, and it is stated
# rather than left to look like a broken feed.
NOVIG_PUBLIC_TIER_REFUSAL = (
    "novig_public_tier_is_anonymized: reportTicker/contractSeries name a "
    "category, never a specific bet; a per-bet price needs the credentialed "
    "REST tier"
)


@dataclass(frozen=True)
class Quote:
    """One price for one bet, from one source, with its age."""

    key: str
    source: str
    sport: str
    market: str
    side: str
    probability: float | None
    american: int | None
    line: float | None
    fetched_at: float
    # Carried through so a caller can attribute a fill or a refusal without
    # re-deriving it. `venue_ref` is the venue's own identifier -- Kalshi's
    # ticker, Polymarket's slug -- which is what makes an order placeable.
    venue_ref: str | None = None
    # `#603`. WHICH FIXTURE THIS PRICE IS FOR, as `venue_quote_adapters.
    # game_token` renders it: both clubs, canonicalised and sorted.
    #
    # None means the source could not name the game -- NOT that the game does
    # not matter. The match loop treats the two differently on purpose: a quote
    # that names a DIFFERENT fixture is rejected, while a quote that names none
    # is allowed through exactly as it is today. That asymmetry is deliberate
    # and is the reason this change cannot regress coverage: it can only ever
    # remove a match that is provably wrong.
    game: str | None = None
    # Kalshi's `close_time` for this contract, carried only so the date check
    # can recognise Kalshi's PLACEHOLDER-dated NCAAF games (todo `#710`,
    # `kalshi_placeholder_date`). In memory only; nothing persists it.
    venue_close_time: str | None = None

    def age_seconds(self, *, now: float | None = None) -> float:
        return max(0.0, (time.time() if now is None else now) - float(self.fetched_at))


@dataclass
class SourceOutcome:
    """What one source did. Rule 2: three answers, never conflated.

    `status` is one of:
        ok        quotes were produced
        no_rows   the source ran and had nothing to say
        disabled  switched off, deliberately
        refused   cannot work at all (a capability gap, e.g. Novig's public tier)
        error     it tried and failed
    """

    source: str
    status: str
    reason: str | None = None
    quotes: list[Quote] = field(default_factory=list)
    age_seconds: float | None = None

    @property
    def usable(self) -> bool:
        return self.status == "ok" and bool(self.quotes)


def source_enabled(name: str) -> bool:
    raw = str(os.environ.get(_ENABLE_ENV.format(name=name.upper())) or "").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return bool(_DEFAULT_ENABLED.get(name, False))


def freshness_ceiling_seconds(sport: str, *, is_live: bool = False) -> int:
    """The SAME ceiling `recommendation_engine` will apply downstream.

    Imported rather than reimplemented: a fan-in that used its own idea of
    "fresh" would happily emit quotes the gate then rejects, and the two
    numbers would drift apart silently. If that import ever fails, this
    refuses to guess -- 0 means "no opinion", never "everything passes".
    """
    try:
        from syndicate.features.shared.recommendation_engine import (
            _candidate_freshness_ceiling_seconds,
        )

        return int(_candidate_freshness_ceiling_seconds(str(sport or ""), is_live=is_live))
    except Exception:
        return 0


def select_quote(quotes: Sequence[Quote], *, now: float | None = None) -> Quote | None:
    """FRESHNESS FIRST, source order only as a tie-break.

    Rule 1. The 2026-08-04 incident was precedence beating recency: a stale
    copy shadowed a freshly pulled one and every MLB candidate silently read
    `history_points=0`. Sorting the other way round makes that impossible.
    """
    usable = [q for q in quotes if q is not None]
    if not usable:
        return None
    order = {name: index for index, name in enumerate(SOURCES)}
    return sorted(
        usable,
        key=lambda q: (round(q.age_seconds(now=now), 3), order.get(q.source, len(SOURCES))),
    )[0]


def collect_quotes(
    sport: str,
    selected_date: str,
    *,
    adapters: Mapping[str, Callable[[str, str], SourceOutcome]] | None = None,
    now: float | None = None,
    games: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run every enabled source and report what each one actually did.

    Never raises for a source problem: one venue being unreachable must not
    cost the others' quotes, and the whole point is comparing across them.
    """
    registry = dict(adapters if adapters is not None else _default_adapters(games))
    outcomes: list[SourceOutcome] = []

    for name in SOURCES:
        if not source_enabled(name):
            outcomes.append(SourceOutcome(source=name, status="disabled", reason="switched_off"))
            continue
        adapter = registry.get(name)
        if adapter is None:
            outcomes.append(SourceOutcome(source=name, status="error", reason="no_adapter_registered"))
            continue
        try:
            outcome = adapter(str(sport or ""), str(selected_date or ""))
        except Exception as exc:  # noqa: BLE001 -- named, never fatal to the sweep
            outcomes.append(
                SourceOutcome(source=name, status="error", reason=f"{type(exc).__name__}: {exc}")
            )
            continue
        if not isinstance(outcome, SourceOutcome):
            outcomes.append(
                SourceOutcome(source=name, status="error", reason=f"adapter_returned_{type(outcome).__name__}")
            )
            continue
        # Rule 3: a source that ran and produced nothing is NOT ok.
        if outcome.status == "ok" and not outcome.quotes:
            outcome = SourceOutcome(source=name, status="no_rows", reason="source_returned_zero_quotes")
        outcomes.append(outcome)

    by_key: dict[str, list[Quote]] = {}
    for outcome in outcomes:
        for quote in outcome.quotes:
            by_key.setdefault(quote.key, []).append(quote)

    selected = {key: select_quote(quotes, now=now) for key, quotes in by_key.items()}
    ceiling = freshness_ceiling_seconds(sport)
    # The number that actually predicts the downstream gate. Reported per
    # selection rather than per source, because the gate is per candidate.
    within = sum(
        1 for q in selected.values()
        if q is not None and (ceiling <= 0 or q.age_seconds(now=now) <= ceiling)
    )
    return {
        "status": "ok",
        "sport": str(sport or ""),
        "selected_date": str(selected_date or ""),
        "quotes": selected,
        "keys": len(selected),
        "ceiling_seconds": ceiling,
        # If this is well below `keys`, the board is about to drop candidates
        # for age -- visible HERE, one stage before the rejection that cost a
        # whole slate on 2026-08-24.
        "within_ceiling": within,
        "beyond_ceiling": len(selected) - within,
        "by_source": {
            o.source: {
                "status": o.status,
                "reason": o.reason,
                "quotes": len(o.quotes),
                "age_seconds": o.age_seconds,
            }
            for o in outcomes
        },
        # Rule 4: which source won, and how often. A price with no attribution
        # cannot be checked against the ceiling that rejected it.
        "selected_by_source": _count_by_source(selected.values()),
    }


def _count_by_source(quotes) -> dict[str, int]:
    counts: dict[str, int] = {}
    for quote in quotes:
        if quote is None:
            continue
        counts[quote.source] = counts.get(quote.source, 0) + 1
    return counts


# The venues that quote a LIVE market continuously, and therefore the only
# sources whose `fetched_at` may stand in for `book_age_seconds` (see gate 3 in
# `stamp_candidate_freshness`). Named explicitly rather than "anything not
# oddsapi": an aggregator shard is a periodic capture, not an observation of the
# market moving, and treating its age as a book clock is precisely the
# laundering `opportunity_gate` exists to prevent.
_LIVE_QUOTING_VENUES = frozenset({"kalshi", "polymarket_us"})


def stamp_candidate_freshness(candidate: dict[str, Any], quote: Quote | None) -> dict[str, Any]:
    """THE SEAM. Put the quote's age behind the fields the gates read.

    THERE ARE TWO GATES AND THEY READ DIFFERENT FIELDS. Missing the second is
    why a venue-priced row could still age out:

      1. `recommendation_engine._candidate_age_seconds` reads `last_updated`,
         falling back to `updated_epoch`. Rejects as `stale_beyond_sla`
         (6h mlb/wnba, 24h soccer).

      2. `layer2_board._row_quote_age_seconds` reads
         `row["quote"]["quote_seen_age_seconds"]`, falling back to
         `quote["book_age_seconds"]`. Rejects as `beyond_quote_age`
         (SHORTLIST_MAX_QUOTE_AGE_SECONDS, 14h).

    MEASURED 2026-08-24 23:23Z, which is why this stamps both:

        LAYER2_SHORTLIST rows=0 considered=8600
          beyond_quote_age=6184  beyond_horizon=2416

    **71.9% of the board died on gate 2**, the one nobody was looking at, while
    gate 1 was improving. Stamping only `last_updated` would have fixed the gate
    that was already recovering and left the one actually emptying the board.

    `book_age_seconds` is DELIBERATELY NOT TOUCHED. It answers a different
    question -- "has the market moved" rather than "how old is our observation"
    -- and `opportunity_gate`'s live/pregame checks read it for that. Its own
    docstring says so, and overwriting it would make a motionless market look
    like a moving one.

    Returns the candidate unchanged when there is no quote. A missing price must
    not refresh a timestamp: that laundering is worse than an honest stale row,
    because it defeats the gate rather than passing it.
    """
    if quote is None:
        return candidate
    stamped = dict(candidate)
    stamped["last_updated"] = _iso(quote.fetched_at)
    stamped["updated_epoch"] = float(quote.fetched_at)
    stamped["price_source"] = quote.source

    # Gate 2. The nested `quote` block is copied rather than mutated in place:
    # these rows are shared across the build, and mutating a nested dict would
    # age-stamp rows this quote was never applied to.
    existing = candidate.get("quote")
    quote_block = dict(existing) if isinstance(existing, Mapping) else {}
    quote_block["quote_seen_age_seconds"] = quote.age_seconds()
    quote_block["quote_source"] = quote.source

    # GATE 3, AND IT IS THE ONE THAT EMPTIED THE LIVE BOARD.
    #
    # `opportunity_gate` reads `book_age_seconds` for a check neither gate above
    # covers, and its ceiling collapses 96x the moment a game starts:
    #
    #     LIVE_MARKET_MAX_AGE_SECONDS    =    900   (15 min, once live)
    #     PREGAME_MARKET_MAX_AGE_SECONDS = 86,400   (24 hr, before)
    #
    # MEASURED 2026-08-25T03:13:38Z, with every other explanation ruled out:
    #
    #     mlb  cand=1302 scored=1300 priced=1390 opps=0 lanes={'dead': 1302}
    #     wnba cand=1225 scored=1225 priced=1247 opps=0 lanes={'dead': 1225}
    #     nfl  ... lanes={'opportunity': 112, 'watchlist': 226, 'dead': 2304}
    #
    #     GAME_STATE_JOIN sport=mlb  chips=25 rows_matched=816 unmatched=None
    #     GAME_STATE_JOIN sport=wnba chips=5  rows_matched=643 unmatched=None
    #
    # The join is HEALTHY -- which is exactly why MLB and WNBA take the
    # `state == "live"` branch that NFL and soccer never reach, and then fail
    # its 15-minute clock on an OddsAPI `book_age` measured in hours. 100% of
    # both sports went dead; the two pregame sports were untouched.
    #
    # ONLY FOR A GENUINELY VENUE-PRICED ROW, and that restriction is the whole
    # safety argument. This function's own docstring says `book_age_seconds` is
    # deliberately not touched because it answers "has the market MOVED", not
    # "how old is our observation" -- and blanket-stamping it would defeat the
    # one check standing between us and a stale price on a live game, which is
    # the most dangerous row on the board with real money armed.
    #
    # What makes it defensible here: this row was just repriced from Kalshi or
    # Polymarket, venues that quote the live market continuously. For such a row
    # the venue's own `fetched_at` IS when the market was last observed moving,
    # so `book_age` and `quote_seen_age` describe the same event and agreeing is
    # correct rather than laundering.
    #
    # NEVER WIDENS. `min()` against any existing value means a book that really
    # is fresher keeps its number, and a row can only ever get YOUNGER by the
    # amount the venue actually just observed -- never older, never invented.
    if quote.source in _LIVE_QUOTING_VENUES:
        venue_age = quote.age_seconds()
        existing_age = quote_block.get("book_age_seconds")
        try:
            existing_age = float(existing_age) if existing_age is not None else None
        except (TypeError, ValueError):
            existing_age = None
        quote_block["book_age_seconds"] = (
            venue_age if existing_age is None else min(existing_age, venue_age)
        )
        # Named so a reader can tell a venue-refreshed clock from a book's own.
        quote_block["book_age_source"] = quote.source

    stamped["quote"] = quote_block

    if quote.venue_ref:
        stamped["venue_ref"] = quote.venue_ref
    return stamped


def _doubleheader_ranks_for(rows: Sequence[Mapping[str, Any]], sport: str) -> tuple[dict[str, int], set[str]]:
    """Each row event's doubleheader half for this sport (`doubleheader_event_ranks`).

    Rows are grouped on the SAME club-pair token the fan-in keys game lines by
    (`game_token`), falling back to the raw names for a sport with no club map.
    """
    from syndicate.features.shared.doubleheader import doubleheader_event_ranks
    from syndicate.features.shared.venue_quote_adapters import game_token

    def _fixture(row: Mapping[str, Any]) -> Any:
        if str(row.get("sport") or sport).strip().lower() != sport:
            return None
        home, away = row.get("home_team"), row.get("away_team")
        if not (home and away):
            return None
        return game_token(sport, home, away) or (str(home), str(away))

    return doubleheader_event_ranks(rows, fixture_of=_fixture)


def _keys_for_half(
    keys: Sequence[str], row: Mapping[str, Any], ranks: Mapping[str, int], unrankable: set[str]
) -> tuple[list[str], str | None]:
    """A doubleheader row looks up ONLY its own half's keys (`doubleheader_quote_key`).

    Returns ``(keys, outcome)``: outcome ``"qualified"`` for a ranked half,
    ``"unrankable"`` (no keys at all -- the half cannot be named, so no quote
    may attach) or None for an ordinary game, whose keys are unchanged. An
    ordinary row never meets a `|dh<n>` key, and a doubleheader row never meets
    a half-blind one: a quote that does not say which half it prices is the
    other half's price as often as not.
    """
    from syndicate.features.shared.venue_quote_adapters import doubleheader_quote_key

    event_id = str(row.get("event_id") or "").strip()
    if event_id in ranks:
        return [str(doubleheader_quote_key(str(k), ranks[event_id])) for k in keys], "qualified"
    if event_id in unrankable:
        return [], "unrankable"
    return list(keys), None


def apply_venue_quotes(
    rows: Sequence[Mapping[str, Any]],
    selected_date: str,
    *,
    collected_by_sport: Mapping[str, Mapping[str, Any]] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Re-price rows from the freshest venue quote available, and report it.

    GROUPS BY SPORT AND COLLECTS ONCE PER SPORT. The row set spans every active
    sport, while every ceiling, artifact and adapter is per-sport -- a single
    `collect_quotes` call for the whole board would price MLB rows against
    whichever sport happened to be passed in, which is a wrong price rather
    than a missing one.

    ONLY ROWS WE ACTUALLY PRICED ARE STAMPED. A row with no venue quote is
    returned untouched and stays as stale as it really is. Blanket-refreshing
    timestamps would launder staleness through a gate designed to catch it,
    which is the one outcome worse than the empty board this exists to fix.
    """
    from syndicate.features.shared.venue_quote_adapters import quote_key

    by_sport: dict[str, Mapping[str, Any]] = dict(collected_by_sport or {})
    out: list[Mapping[str, Any]] = []
    stamped = 0
    # `#603`. Matches REFUSED because the quote named a different fixture.
    # A zero here after the adapters all name their games is the signal that
    # the cross-game bleed is actually gone; a non-zero one is the fix working.
    cross_game_rejected = 0
    # Matches refused because the venue's own contract id is dated for another
    # day (`_quote_is_for_another_date`).
    cross_date_rejected = 0
    cross_date_counts: dict[str, int] = {}
    ambiguous_unnamed_rejected = 0
    # Quotes DETECTED pricing a different PORTION of the game than the row.
    # `#764`: live-venue quotes naming NO game on a totals/spreads key. Counted
    # whether or not `_UNNAMED_ROLE_KEY_REFUSAL_ENABLED` refuses them.
    unnamed_role_key_detected = 0
    #
    # `_detected`, NOT `_rejected`, and the distinction is the whole point of
    # shipping this before the refusal: while `_SEGMENT_REFUSAL_ENABLED` is
    # False these are counted and STILL USED, so a counter named for a refusal
    # that is not happening would be a log line that lies. `refusing=` on the
    # printed line carries which stage produced the number.
    #
    # Sampled as well as counted, because a count alone cannot say whether the
    # guard is protecting anything or simply never firing.
    segment_mismatch_detected = 0
    segment_mismatch_sample: list[str] = []
    row_claimants: dict[str, dict[str, set[str]]] = {}
    per_source: dict[str, int] = {}
    per_source_by_sport: dict[str, dict[str, int]] = {}
    wanted_by_sport: dict[str, set[str]] = {}
    ceilings: dict[str, int] = {}
    source_status: dict[str, Any] = {}
    unmatched_samples: list[str] = []
    unmatched_by_sport: dict[str, int] = {}
    unmatched_by_sport_sample: dict[str, list[str]] = {}
    dh_by_sport: dict[str, tuple[dict[str, int], set[str]]] = {}
    dh_counts = {"qualified": 0, "unrankable": 0}

    for row in rows:
        sport = str(row.get("sport") or "").strip().lower()
        if not sport:
            out.append(row)
            continue
        if sport not in row_claimants:
            row_claimants[sport] = _key_claimants(rows, sport)
        if sport not in dh_by_sport:
            dh_by_sport[sport] = _doubleheader_ranks_for(rows, sport)
        if sport not in by_sport:
            try:
                # `games` is passed ONLY when the board actually named some.
                #
                # `collect_quotes` is monkeypatched in several suites with a
                # three-argument stub, and an unconditional keyword turns those
                # into a TypeError that the except-clause below swallows into
                # an empty quote pool -- a silent zero, which is the exact
                # failure mode rule 3 of this module exists to prevent. Passing
                # only a non-empty list keeps the stub contract intact and
                # costs nothing: a board with no named fixtures has nothing to
                # resolve a Kalshi ticker against anyway.
                sport_games = _distinct_games(rows, sport)
                by_sport[sport] = (
                    collect_quotes(sport, selected_date, now=now, games=sport_games)
                    if sport_games
                    else collect_quotes(sport, selected_date, now=now)
                )
            except Exception:
                # One sport's venue failure must not cost the others' rows.
                by_sport[sport] = {"quotes": {}}
        payload = by_sport[sport]
        ceilings.setdefault(sport, payload.get("ceiling_seconds"))
        if sport not in source_status and payload.get("by_source"):
            source_status[sport] = payload.get("by_source")

        # DERIVED from the row, not read off it. A board row carries no
        # `venue_quote_key`, so requiring one would have matched nothing and
        # reported a confident `stamped=0` -- the "zero that looks like a
        # working feed" failure this module documents three times over.
        keys, dh_outcome = _keys_for_half(_candidate_keys(row, sport), row, *dh_by_sport[sport])
        if dh_outcome:
            dh_counts[dh_outcome] += 1
        # Every key this sport ASKED FOR, for the overlap counter below.
        wanted_by_sport.setdefault(sport, set()).update(str(k) for k in keys)
        quotes_for_sport = payload.get("quotes") or {}
        from syndicate.features.shared.venue_quote_adapters import event_game_token, game_token

        quote = None
        key = keys[0] if keys else None
        row_game = game_token(sport, row.get("home_team"), row.get("away_team")) or event_game_token(
            row.get("event_id")
        )
        for candidate in keys:
            found = quotes_for_sport.get(str(candidate))
            if found is None:
                continue
            # `#603`. A QUOTE THAT NAMES A DIFFERENT FIXTURE IS NOT THIS ROW'S
            # PRICE, however well its key matched.
            #
            # This is the safety property, and it is deliberately NOT the key
            # shape. The bare key above still exists so nothing regresses, and
            # a bare match can still land on another game's quote -- this is
            # what stops it being used. Measured 2026-08-29: `over 7.5 @ -400`
            # answered four different games at once, one worth ~2% and one
            # already decided.
            #
            # ASYMMETRIC ON PURPOSE. `quote.game is None` means the SOURCE could
            # not name the fixture, not that the fixture is irrelevant; those
            # quotes pass exactly as they do today, so this can only ever remove
            # a match that is provably wrong. Tightening that to "no game, no
            # match" is the right end state and belongs with the adapter work
            # that makes every source name its game -- doing it now would take
            # coverage to zero on sources that have not been converted.
            if found.game and row_game and found.game != row_game:
                cross_game_rejected += 1
                continue
            # A QUOTE DATED FOR ANOTHER DAY. The guard above needs the quote to
            # NAME a game, and on NCAAF and NHL nothing does -- see
            # `_quote_is_for_another_date` for the 35-of-87 measurement.
            if _quote_is_for_another_date(found, row, cross_date_counts):
                cross_date_rejected += 1
                continue
            # `#603` second pass, SAME RULE AS THE GRID PATH. Two paths
            # disagreeing about whether a quote may answer a row is a join that
            # works on whichever one you happen to read -- the exact failure
            # that made the first pass land on the function production does not
            # run. Both call the same two helpers.
            if _unconfirmed_on_a_contested_key(
                found, row_game, candidate, row_claimants.get(sport) or {}
            ):
                ambiguous_unnamed_rejected += 1
                continue
            # `#764`, SAME RULE AND SAME HELPER AS THE GRID PATH. The check
            # above only sees the board's games; a live venue lists more, so a
            # quote naming no game on a role key may be another game's line.
            if _unnamed_venue_quote_on_a_role_key(found, row.get("market")):
                unnamed_role_key_detected += 1
                if _UNNAMED_ROLE_KEY_REFUSAL_ENABLED:
                    continue
            # A QUOTE FOR A DIFFERENT PORTION OF THE GAME IS NOT THIS ROW'S
            # PRICE, however well its key matched. Same rule and same helper as
            # the grid path below -- two paths disagreeing about whether a
            # quote may answer a row is a join that works on whichever one you
            # happen to read, which is the failure `#603` already paid for
            # here. See `_segment_disagrees` for the measurement.
            if _segment_disagrees(sport, row, found):
                segment_mismatch_detected += 1
                _note_segment_mismatch(segment_mismatch_sample, sport, row, found)
                if _SEGMENT_REFUSAL_ENABLED:
                    continue
            quote, key = found, candidate
            break
        if quote is None:
            # WHAT THE UNMATCHED KEY ACTUALLY LOOKED LIKE, bounded to a handful.
            #
            # MEASURED 2026-08-25T00:02Z: polymarket_us contributed 3,106 quotes
            # across mlb/wnba/nfl and won ZERO selections
            # (`selected_by_source={'kalshi': 237}`). Losing a freshness contest
            # explains losing SOME; it cannot explain losing all of them, because
            # on a game-line row Kalshi offers no quote at all and Polymarket
            # should win by default.
            #
            # `stamped` alone cannot tell a key-space mismatch from a venue that
            # genuinely lists nothing -- the same confusion that made the OddsAPI
            # adapter silently inert on a DIFFERENT key space for an entire
            # evening. So record the board's key beside the keys the sources
            # actually offered, and let the log settle it instead of an argument.
            if len(unmatched_samples) < _UNMATCHED_SAMPLE_LIMIT:
                unmatched_samples.append(str(key))
            # PER SPORT, because the global list above answers the wrong
            # question. It is one pool of 8 filled in row order, so whichever
            # sport has the most rows takes every slot: read on production
            # 2026-08-27 it was eight `mlb|spreads|...` keys while the counts
            # beside it said `nfl: 1244, soccer: 11365`. The two sports with
            # the largest gaps were the two the sample could not show, so the
            # diagnostic could name the size of the problem and never its shape.
            bucket = unmatched_by_sport_sample.setdefault(sport, [])
            if len(bucket) < _UNMATCHED_SAMPLE_LIMIT and str(key) not in bucket:
                bucket.append(str(key))
            unmatched_by_sport[sport] = unmatched_by_sport.get(sport, 0) + 1
            out.append(row)
            continue
        out.append(stamp_candidate_freshness(dict(row), quote))
        stamped += 1
        per_source[quote.source] = per_source.get(quote.source, 0) + 1
        # PER SPORT, because the global tally cannot answer the question people
        # actually ask of it. "Is kalshi matching soccer?" was unanswerable from
        # `selected_by_source` on 2026-08-27 -- it showed `kalshi: 2533` across
        # five sports at once, so a source could be carrying one sport entirely
        # and contributing nothing to another and the line would read the same.
        # `by_source` already reports what each source OFFERED per sport; this
        # is the other half, what it actually WON.
        by_sport_bucket = per_source_by_sport.setdefault(sport, {})
        by_sport_bucket[quote.source] = by_sport_bucket.get(quote.source, 0) + 1

    # `#603`. EMITTED FROM HERE, because the caller does not print it.
    #
    # `layer2_shortlist`'s `VENUE_REPRICE` line reports `stamped`/`unstamped`/
    # `by_source` and NOT this counter, and that file belongs to another lane.
    # A counter that exists only in a return value nothing prints is invisible
    # in production -- which is the instrument-blindness failure this repo has
    # recorded five times over: a healthy reading is evidence only once you
    # know what makes it read unhealthy.
    #
    # ONLY WHEN NON-ZERO, so a quiet board adds no line. A non-zero count is
    # the fix WORKING -- it is quotes that named the wrong fixture and were
    # refused -- so this is a success signal, not an error, and it says so.
    if cross_game_rejected:
        print(
            "[venue_quote_fanin] CROSS_GAME_REJECTED"
            f" count={cross_game_rejected} rows_in={len(rows)} stamped={stamped}"
            " -- quotes refused because they named a DIFFERENT fixture (#603)",
            flush=True,
        )

    # UNCONDITIONAL, INCLUDING THE ZERO: a guard that prints only when it fires
    # cannot tell "refused nothing" from "never ran".
    print(
        "[venue_quote_fanin] CROSS_DATE_REJECTED_ROWS"
        f" count={cross_date_rejected} rows_in={len(rows)} stamped={stamped}"
        f" placeholder_accepted={cross_date_counts.get('placeholder_accepted', 0)}"
        " -- venue quotes refused because the contract id is dated for another day",
        flush=True,
    )

    print(
        "[venue_quote_fanin] AMBIGUOUS_UNNAMED_REJECTED_ROWS"
        f" count={ambiguous_unnamed_rejected} rows_in={len(rows)} stamped={stamped}"
        " -- unnamed venue quotes refused for a key >1 game claims (#603)",
        flush=True,
    )

    # `#764`. UNCONDITIONAL, INCLUDING THE ZERO.
    print(
        "[venue_quote_fanin] UNNAMED_ROLE_KEY_ROWS"
        f" count={unnamed_role_key_detected} rows_in={len(rows)} stamped={stamped}"
        f" refusing={_UNNAMED_ROLE_KEY_REFUSAL_ENABLED}"
        " -- live-venue quotes naming NO game on a totals/spreads key (#764);"
        " refusing=False means counted and still used",
        flush=True,
    )

    # UNCONDITIONAL, INCLUDING THE ZERO, AND WITH THE SAMPLE BESIDE IT. The
    # 2026-09-05 audit could not tell "the guard is fine" from "the guard is
    # not on this path", because the counter it read
    # (`segment_has_no_matching_series`) belongs to the OTHER join. A counter
    # that appears only when it fires cannot distinguish "ran and refused
    # nothing" from "never ran", and that ambiguity is what let this defect
    # live for a day after it was suspected.
    print(
        "[venue_quote_fanin] SEGMENT_MISMATCH_ROWS"
        f" count={segment_mismatch_detected} rows_in={len(rows)} stamped={stamped}"
        f" sample={segment_mismatch_sample} refusing={_SEGMENT_REFUSAL_ENABLED}"
        " -- venue quotes pricing a DIFFERENT portion of the game."
        " refusing=False means COUNTED AND STILL USED: this is the defect's"
        " size, not its repair",
        flush=True,
    )

    return {
        "rows": out,
        "rows_in": len(rows),
        "stamped": stamped,
        "cross_game_rejected": cross_game_rejected,
        "cross_date_rejected": cross_date_rejected,
        # Doubleheader rows keyed to their own half (`qualified`) and rows
        # whose half could not be named (`unrankable`, left unpriced). Zero on
        # a day with no doubleheader; absence of the FIELD means undeployed.
        "doubleheader_rows": dict(dh_counts),
        "ambiguous_unnamed_rejected": ambiguous_unnamed_rejected,
        "segment_mismatch_detected": segment_mismatch_detected,
        "unnamed_role_key_detected": unnamed_role_key_detected,
        "unnamed_role_key_refusal_enabled": _UNNAMED_ROLE_KEY_REFUSAL_ENABLED,
        "segment_refusal_enabled": _SEGMENT_REFUSAL_ENABLED,
        "segment_mismatch_sample": list(segment_mismatch_sample),
        # The number that predicts whether this actually helped. Rows left
        # unstamped keep whatever age they had and will be gated on it.
        "unstamped": len(rows) - stamped,
        "sports": sorted(by_sport.keys()),
        "ceiling_seconds_by_sport": ceilings,
        "selected_by_source": per_source,
        # {sport: {source: wins}}. Sports with zero selections are ABSENT rather
        # than zero-filled -- a sport that produced no rows at all and a sport
        # whose every row lost are different facts, and `unmatched_by_sport`
        # beside this tells them apart.
        "selected_by_source_by_sport": per_source_by_sport,
        # {sport: {source: {offered, wanted_overlap}}}. THE QUESTION THIS
        # ANSWERS, which nothing else here could: a source with quotes and zero
        # selections is either offering bets the board never asks for, or
        # offering the right bets and losing on freshness. Those need opposite
        # fixes and looked identical.
        #
        # Measured 2026-08-27: kalshi offered 173 SOCCER quotes at 165s -- the
        # freshest feed of the four -- and won ZERO. The four sampled keys were
        # Belgian clubs (`oh leuven`, `kaa gent`, `anderlecht`, `kv kortrijk`)
        # and NONE of them appears among the 161 clubs the board carried that
        # day, which suggests different FIXTURES rather than a key-shape
        # mismatch. A sample of four cannot settle that; this counter can.
        "offered_overlap_by_sport": _offered_overlap(by_sport, wanted_by_sport),
        "by_source": source_status,
        # THE TWO SIDES OF THE JOIN, SAMPLED, so a key-space mismatch is
        # readable rather than inferred. `unmatched_sample` is what the BOARD
        # asked for; `offered_sample` is what each SOURCE had. If they are
        # shaped differently -- a team's short name against its full name, say
        # -- these two lines say so at a glance.
        "unmatched_by_sport": unmatched_by_sport,
        "unmatched_sample": unmatched_samples,
        # Distinct keys only, per sport: 1,244 unmatched nfl rows are not 1,244
        # distinct shapes, and a sample that repeats one key eight times is a
        # sample of one.
        "unmatched_sample_by_sport": unmatched_by_sport_sample,
        "offered_sample": _offered_sample(by_sport),
    }


_UNMATCHED_SAMPLE_LIMIT = 8
_OFFERED_SAMPLE_LIMIT = 4
_SEGMENT_MISMATCH_SAMPLE_LIMIT = 6


def _note_segment_mismatch(
    bucket: list[str], sport: str, row: Mapping[str, Any], quote: Any
) -> None:
    """Record WHAT was refused, bounded and de-duplicated.

    BOTH HALVES OF THE PAIRING, and the venue's own identifier for the
    contract. A count says how big the problem is and never what shape it is --
    the failure `unmatched_by_sport_sample` was added for two files up. With
    the ticker here, "which contract priced this row" stops being a question
    only a deploy can answer, which is precisely what could not be answered
    about the 2026-09-06 board rows: `venue_ref` is stamped on `best[side]` and
    `layer2_board`'s quote projection copies a FIXED field list that omits it,
    so no board row has ever carried it.

    DISTINCT SHAPES ONLY. One mis-binding repeats across every rung of a
    ladder, and a sample that shows the same pairing six times is a sample of
    one.
    """
    entry = (
        f"{sport}|{_row_segment(row)}|{row.get('market')}"
        f"|{row.get('line')} <- {getattr(quote, 'source', None)}"
        f"|{_quote_segment(sport, quote)}|{getattr(quote, 'market', None)}"
        f"|{getattr(quote, 'venue_ref', None)}"
    )
    if entry not in bucket and len(bucket) < _SEGMENT_MISMATCH_SAMPLE_LIMIT:
        bucket.append(entry)


def _bump_matched_series(
    counts: dict[str, int], sport: str, row: Mapping[str, Any], quote: Any
) -> None:
    """`{'<row segment>|<venue>|<series>': n}` for every reprice that survived.

    THE SERIES, NOT THE TICKER. A ladder puts a dozen tickers on one series and
    the identity that decides correctness is the series -- `KXMLBTOTAL` is the
    whole game and `KXMLBF5TOTAL` is five innings, whatever the strike. Kalshi
    tickers are `<SERIES>-<event><suffix>`; Polymarket slugs carry no series, so
    they report the venue alone rather than a guessed prefix.
    """
    ref = str(getattr(quote, "venue_ref", None) or "")
    source = str(getattr(quote, "source", None) or "?")
    series = ref.split("-", 1)[0] if (source == "kalshi" and "-" in ref) else "-"
    key = f"{_row_segment(row)}|{source}|{series}"
    counts[key] = counts.get(key, 0) + 1


# Markets whose SIDE is a role (`over`/`under`, `home`/`away`) rather than a
# club or a player, so the key names no fixture on its own. `h2h` is
# deliberately absent -- its side IS the club. See `_candidate_keys`.
_ROLE_KEYED_MARKETS = {"totals", "totals_alt", "spreads", "spreads_alt"}


def _row_game_token(row: Mapping[str, Any], sport: str) -> str | None:
    """The fixture identity for a board OR grid row. ONE definition, two callers.

    `#603`. Both `apply_venue_quotes` and `apply_venue_quotes_to_grid` need this
    and they MUST agree: a row that keys one way in one path and another way in
    the other is a join that works on whichever path you happen to read.

    Club pair first (mlb/nfl/wnba/soccer), our own `event_id` second (ncaaf and
    any other sport with no club map). See `venue_quote_adapters.game_token` and
    `event_game_token`.
    """
    from syndicate.features.shared.venue_quote_adapters import event_game_token, game_token

    return game_token(sport, row.get("home_team"), row.get("away_team")) or event_game_token(
        row.get("event_id")
    )


def _quote_is_for_another_game(quote: Any, row_game: str | None) -> bool:
    """True when the quote NAMES a fixture and it is not this row's.

    `quote.game is None` is NOT another game -- it means the source could not
    name one, and those pass exactly as they did before `#603`. The asymmetry is
    what makes this incapable of removing a match that was not provably wrong.
    """
    quote_game = getattr(quote, "game", None)
    return bool(quote_game and row_game and quote_game != row_game)


# A Polymarket slug's fixture date: `tsc-nba-gs-lal-2026-10-21-232pt5`,
# `aec-nhl-wpg-stl-2026-10-20`. Soccer slugs carry none (`atc-sea-liv-vil`).
_SLUG_DATE = re.compile(r"(?:^|-)(\d{4}-\d{2}-\d{2})(?:-|$)")

# The two ends of the US calendar. A game's date is its LOCAL date, and a US
# kickoff is never local to anything east of New York or west of Honolulu, so
# the venue's date must be one of these two -- which are the same date for any
# start before 04:00Z and adjacent dates after it. Nothing wider is accepted.
_US_CALENDAR_ENDS = ("America/New_York", "Pacific/Honolulu")


def _venue_ref_game_date(quote: Any) -> str | None:
    """The fixture date the VENUE's own identifier carries, or None.

    The venue names the date in the contract id itself, which is the one piece
    of identity that survives when neither side can name the game: NCAAF and NHL
    get no `game_token` at all, so `Quote.game` is None on exactly the sports
    that were mis-joined.
    """
    ref = str(getattr(quote, "venue_ref", None) or "").strip()
    if not ref:
        return None
    source = str(getattr(quote, "source", None) or "").strip().lower()
    if source == "kalshi":
        from syndicate.features.shared.kalshi_catalogue import game_date_from_ticker

        return game_date_from_ticker(ref)
    if source.startswith("polymarket"):
        match = _SLUG_DATE.search(ref.lower())
        return match.group(1) if match else None
    return None


def _row_game_dates(row: Mapping[str, Any]) -> frozenset[str]:
    """The local calendar dates this row's kickoff can carry. Empty = unknown."""
    text = str(row.get("commence_time") or "").strip()
    if not text:
        return frozenset()
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        start = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if start.tzinfo is None:
            return frozenset()
        return frozenset(
            start.astimezone(ZoneInfo(zone)).date().isoformat() for zone in _US_CALENDAR_ENDS
        )
    except (ValueError, KeyError):
        return frozenset()


def _quote_is_for_another_date(
    quote: Any, row: Mapping[str, Any], counts: dict[str, int] | None = None
) -> bool:
    """True when the venue's contract id is dated for a different day than the row.

    MEASURED on the fleet shortlist 2026-10-20 18:10Z: 35 of 87 rows carrying a
    Kalshi ticker held ANOTHER game's -- `UM @ TRO` (10-24) priced from
    `KXNCAAFGAME-26OCT29TROYJMU-TROY`, `DET @ SEA` (10-20) from
    `KXNHLGAME-26OCT26DETEDM-DET` at +144 against a ~-110 consensus. None of the
    game guards could see it:

    * `Quote.game` is None for NCAAF and NHL (no `game_token`), so
      `_quote_is_for_another_game` has nothing to compare.
    * An h2h key is the CLUB, and `_key_claimants` maps role keys only, so a
      club key always looks uncontested to `_unconfirmed_on_a_contested_key`.
    * `kalshi_outcome` never reads `selected_date`; `kalshi_markets.json` lists
      every open date, so the club's NEXT game answers the same club key.

    Proves a mismatch or returns False. An undatable quote or an undated row is
    UNKNOWN, which the game guards above already own; this adds a refusal only
    where the venue's own id says, in so many words, that it is another day.
    """
    quote_date = _venue_ref_game_date(quote)
    if not quote_date:
        return False
    row_dates = _row_game_dates(row)
    if not row_dates or quote_date in row_dates:
        return False
    # THE ONE EXCEPTION, the same predicate the order guard calls, so the board
    # and the order path cannot disagree (user decision 2026-10-20, todo
    # `#710`): Kalshi's placeholder-dated NCAAF games -- one day early, Kalshi
    # time at the 03:00Z placeholder, teams matched. Anything else: refused.
    if _placeholder_accepts(quote, row):
        if counts is not None:
            counts["placeholder_accepted"] = counts.get("placeholder_accepted", 0) + 1
        return False
    return True


def _placeholder_accepts(quote: Any, row: Mapping[str, Any]) -> bool:
    if str(getattr(quote, "source", None) or "").strip().lower() != "kalshi":
        return False
    try:
        from syndicate.features.shared.kalshi_placeholder_date import (
            eastern_game_date,
            kalshi_event_time,
            placeholder_one_day_early,
        )

        accepted, _detail = placeholder_one_day_early(
            getattr(quote, "venue_ref", None),
            eastern_game_date=eastern_game_date(row.get("commence_time")),
            away_team=row.get("away_team"),
            home_team=row.get("home_team"),
            sport=row.get("sport") or getattr(quote, "sport", None),
            kalshi_time=kalshi_event_time({"close_time": getattr(quote, "venue_close_time", None)}),
        )
        return bool(accepted)
    except Exception:  # noqa: BLE001 -- unknown keeps the refusal
        return False


def _distinct_games(
    rows: Sequence[Mapping[str, Any]], sport: str
) -> list[dict[str, Any]]:
    """One entry per GAME for this sport, in `match_event_blob`'s shape.

    DISTINCT, for the reason `kalshi_board_join._resolve_event` already states:
    "the board carries one row per market per game, so feeding every row in
    would make an ordinary slate look ambiguous." A blob that matches two
    entries of the same game would be refused as ambiguous and the quote would
    lose its game for no reason.
    """
    seen: dict[str, dict[str, Any]] = {}
    for row in rows:
        # A MALFORMED ROW IS SKIPPED, NOT RAISED ON. `apply_venue_quotes_to_grid`
        # guards its own loop against a non-mapping row, and this pre-pass --
        # added with `#603` and running BEFORE that loop -- did not, so a single
        # `None` in the grid raised `AttributeError` and took the whole venue
        # reprice with it. Caught by `test_a_malformed_grid_row_does_not_raise`,
        # which was already asserting exactly this and was already red.
        if not isinstance(row, Mapping):
            continue
        if str(row.get("sport") or "").strip().lower() != sport:
            continue
        event_id = str(row.get("event_id") or "").strip()
        home, away = row.get("home_team"), row.get("away_team")
        if not (event_id and home and away) or event_id in seen:
            continue
        seen[event_id] = {
            "event_id": event_id,
            "home_team": home,
            "away_team": away,
            # The game's local calendar dates (`_row_game_dates`, the same predicate
            # `_quote_is_for_another_date` uses). Read ONLY by the Kalshi adapter's
            # reversed-order retry, which tries a game only on the ticker's own date
            # (`_KALSHI_FANIN_REVERSED_ORDER_ENABLED`). Deliberately NOT
            # `commence_time`: `match_event_blob` reads that key to split doubleheaders
            # and ambiguous pairs, and the straight match must stay byte-identical.
            "start_dates": tuple(sorted(_row_game_dates(row))),
        }
    return list(seen.values())


def _venue_freshness_ceiling() -> float:
    """The ceiling the age distribution is judged against.

    Read from `venue_basis_edge` rather than restated here, so the log line
    cannot quote a bar the guard does not actually apply. The two drifting
    apart is how an instrument comes to certify the wrong thing.
    """
    try:
        from syndicate.features.shared.venue_basis_edge import (
            MAX_VENUE_QUOTE_AGE_SECONDS,
        )
    except ImportError:  # pragma: no cover - import-order guard
        return 45.0
    return float(MAX_VENUE_QUOTE_AGE_SECONDS)


def _key_claimants(
    rows: Sequence[Mapping[str, Any]], sport: str
) -> dict[str, set[str]]:
    """For each bare quote key, WHICH GAMES could legitimately claim it.

    `#603`, second pass. The first pass added a game-qualified key and refused a
    quote that NAMES a different fixture. Measured in production 2026-08-30 it
    caught nothing, because the quotes doing the damage NAME NOTHING:

        distinct venue_refs in use      35
        refs answering >1 FIXTURE       11
        rows served by such a ref      108 / 148   (73%)
        KXBELGIANPLGAME-26SEP06BEVOHL-TIE  claimed by 33 fixtures, five countries

    A bare key is `sport|market|side|line` and carries NO GAME TERM, so an
    unnamed quote can answer every row that shares one. One Belgian Pro League
    tie ticker was pricing the draw on Real Madrid, Barcelona, Sheffield United
    and thirty others; a White Sox@Twins totals ticker was the SERVED HEADLINE
    price on Orioles@Athletics at -525.

    So this counts, per key, how many distinct games are in play. That is the
    number the passthrough needs and never had.
    """
    from syndicate.features.shared.venue_quote_adapters import quote_key

    claimants: dict[str, set[str]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("sport") or "").strip().lower() != sport:
            continue
        # EVENT ID, not the team-name token. Identity here must not depend on an
        # alias map -- the alias map is exactly what fails on the sports where
        # this defect lives (soccer and NCAAF were 129 of the 148 rows), and a
        # claimant count that collapses two games into one because it cannot
        # name either would re-open the hole it is closing.
        event_id = str(row.get("event_id") or "").strip()
        if not event_id:
            continue
        market = row.get("market")
        line = _as_float_or_none(row.get("line"))
        # BOTH ROW SHAPES. A grid row carries `sides` (a list); a CANDIDATE row
        # carries `side` (a scalar) -- `_candidate_keys` reads the singular.
        #
        # Reading only `sides` produced an EMPTY map on the candidate path,
        # which made the guard silently inert there: `len(claimants.get(k) or
        # ()) > 1` is False for a key that is simply absent, so "I have no idea"
        # took the permissive branch. That is this repo's own
        # `unknown-must-not-default-permissive` rule, broken in the helper
        # written to enforce a different one. Measured: the first deploy of this
        # guard cut multi-fixture refs 11 -> 6 and stopped there.
        sides = row.get("sides")
        if not sides:
            single = row.get("side")
            sides = [single] if single is not None else []
        for side in sides:
            key = str(quote_key(sport, market, str(side), line))
            claimants.setdefault(key, set()).add(event_id)
    return claimants


def _quote_names_no_game(quote: Any) -> bool:
    return not str(getattr(quote, "game", None) or "").strip()

# `#764`. THE GRID IS NOT THE VENUE'S SLATE.
#
# `_unconfirmed_on_a_contested_key` lets a quote that names no game answer any
# bare key that only ONE GRID GAME claims. Its claimant count sees the board's
# games only, while Kalshi and Polymarket list games the board does not carry,
# so "uncontested on the grid" is not "uncontested" -- and a totals or spreads
# key (`sport|totals|side|line`) holds no game term to tell them apart.
#
# Measured 2026-11-06 (read-only replay of this fan-in, fleet `3d376da7c`, every
# sport with a grid): Kalshi totals that named no game priced 26 board sides,
# and all 26 were ANOTHER game's market. `KXNCAAMBTOTAL-26NOV06CSNKSU-163`
# (CSU Northridge / Kansas St) priced Texas Southern @ LSU 162.5;
# `KXNCAAFTOTAL-26NOV07CINHOU-64` (Cincinnati / Houston) priced Oklahoma St @
# Kansas St at +113 / -117 -- a price that looks entirely normal. The same
# replay found 0 correct sides priced this way, so the refusal removes nothing
# that was measured to be right. Moneylines are untouched: their side IS the
# club, and 143 of 143 unnamed Kalshi moneyline sides were the right game.
#
# ON LIVE ROWS THIS IS NOT COSMETIC. `_reprice_live_benchmark` writes the venue
# into `cells` and sets the books aside; it checks that both sides came from
# ONE VENUE, not one game, and 24 of the 26 were both sides of one ticker. So
# once a game is live the other game's line became its served price and fair.
#
# SCOPE: the two live venues only. OddsAPI's role-keyed quotes also name no
# game on sports without a club map (ncaaf, ncaab, nhl), but its shard is the
# feed the grid is built from, so the grid's claimant count does describe its
# slate. It was not measured here and is deliberately left as it was.
#
# A module constant, like `_SEGMENT_REFUSAL_ENABLED`, so a test can prove the
# refusal is reachable (off != on) and the counter still measures when off.
_UNNAMED_ROLE_KEY_REFUSAL_ENABLED = True


def _unnamed_venue_quote_on_a_role_key(quote: Any, market: Any) -> bool:
    """True when a LIVE VENUE's quote names no game on a row whose market keys
    its side by ROLE (over/under, home/away), so neither the quote nor the key
    can say which game it prices. Detection only: the caller refuses when
    `_UNNAMED_ROLE_KEY_REFUSAL_ENABLED` is on (`#764`)."""
    if str(market or "").strip().lower() not in _ROLE_KEYED_MARKETS:
        return False
    if str(getattr(quote, "source", None) or "").strip().lower() not in _LIVE_QUOTING_VENUES:
        return False
    return _quote_names_no_game(quote)


def _unconfirmed_on_a_contested_key(
    quote: Any,
    row_game: Any,
    candidate_key: Any,
    claimants: Mapping[str, set[str]],
) -> bool:
    """May this quote answer this key? On a CONTESTED key, only if both sides
    NAME the same game.

    THE ASYMMETRY THIS REPLACES, and why it had to go. The first `#603` pass
    documented: *"a quote that names none is allowed through exactly as it is
    today... it can only ever remove a match that is provably wrong."* That was
    true and it was the wrong bar. It made the fix unable to touch the majority
    case, and the majority case was wrong -- 73% of verdict rows were served by
    a ref that answers more than one fixture, and at most one of those can be
    right.

    The rule now is COLLIDABILITY, the same test the verifier uses to decide
    whether a reading means anything: if only one game could have produced this
    key, an unnamed quote answering it is unambiguous and is kept. If two or
    more could, the quote cannot say which and MUST NOT GUESS -- a wrong price
    is worse than no price, because no price shows an empty cell while a wrong
    one shows a spectacular edge.

    Coverage is preserved exactly where it is safe, and nowhere else. A quote
    that DOES name its game is untouched here; `_quote_is_for_another_game`
    owns that case.
    """
    if len(claimants.get(str(candidate_key)) or ()) <= 1:
        # Only one game could have produced this key. Whatever either side can
        # or cannot name, there is nothing to confuse it with.
        return False
    # CONTESTED. Positive confirmation is now REQUIRED, and it takes BOTH
    # names. The first version of this guard asked only whether the QUOTE could
    # name its game, which left the mirror-image hole wide open: when the ROW
    # cannot be named, `_quote_is_for_another_game` also returns False (it
    # cannot prove a mismatch), so a quote naming game X sailed onto a row
    # naming nothing. Measured on `ncaaf`, where `game_token` returns None for
    # every row -- `Memphis Tigers@UNLV Rebels` -> None.
    #
    # Refusing when either half is unnameable is the only rule that is safe in
    # both directions. It costs coverage precisely where identity is unknown,
    # which is where a match cannot be justified anyway.
    quote_game = str(getattr(quote, "game", None) or "").strip()
    row_token = str(row_game or "").strip()
    if not quote_game or not row_token:
        return True
    return quote_game != row_token


# EVERY SPELLING OF "THE WHOLE GAME", FOLDED TO ONE.
#
# THIS IS NOT TIDINESS, IT IS THE DIFFERENCE BETWEEN A GUARD AND AN OUTAGE.
# The first version of `_segment_disagrees` compared `normalize_segment(...)`
# against `full` and refused **10 tests across two suites** whose grid rows
# carry `segment="full_game"` -- i.e. it would have stripped the Kalshi price
# off every whole-game row spelled that way, which is the exact coverage
# collapse a refusal must never cause.
#
# The set is `layer2_board._segment_label`'s, which is a MEASURED list ("30 of
# 102 rows carried a non-`full` segment", served board 2026-08-16) rather than
# one guessed here.
#
# WHICH SPELLING PRODUCTION WRITES, established rather than assumed: `full`.
# `fetch_mlb_oddsapi_local.py:955` and `market_segments.full_game_market_keys`
# both emit it, and the decisive reading is the ORDER path -- its own
# `_segments_agree` compares `segment_for_board_row(row)` to a series segment
# of `full` with NO fold, and `[kalshi_odds] BOARD_JOIN` matched 545-845 board
# rows per join on 2026-09-06. Rows spelled `full_game` would have matched
# ZERO. So the synonym lives in FIXTURES, not in the producer.
#
# It is folded here anyway, and deliberately, because a guard that is correct
# only under the spelling I happened to verify is a guard that fails silently
# the day a second producer appears -- and the cost of being wrong is
# asymmetric: folding can only ever refuse LESS.
_FULL_GAME_TOKENS = frozenset({"", "full", "full_game", "game"})


def _fold_full(token: Any) -> str:
    text = str(token or "").strip().lower()
    return "full" if text in _FULL_GAME_TOKENS else text


def _row_segment(row: Mapping[str, Any]) -> str:
    """The portion of the game a BOARD/GRID row bets.

    `segment_for_board_row` is the ORDER path's own resolver, reused rather
    than reimplemented -- two resolvers is how the halves of a join end up on
    different vocabularies, which this module's `_candidate_keys` docstring
    already says in its own words. It adds the case a plain field read misses:
    a row whose `segment` is empty but whose MARKET name carries the suffix
    (`totals_1st_5_innings`), where the suffix IS the segment.
    """
    try:
        from syndicate.features.shared.kalshi_catalogue import segment_for_board_row
    except Exception:  # pragma: no cover - import guard, not a behaviour branch
        return _fold_full(row.get("segment"))
    return _fold_full(segment_for_board_row(row))


def _quote_segment(sport: str, quote: Any) -> str:
    """The PORTION OF THE GAME a venue quote describes, in the board's words.

    `split_segment_market_key` is the one decoder, reused rather than reparsed
    -- its own docstring names this join as the caller that needs it, because
    a venue produces the FUSED spelling (`totals_1st_5_innings`) while the
    board stores the PAIR (`market='totals'`, `segment='first5'`).

    A market key that does not decode is `full`, and that is the honest reading
    HERE for the same reason `normalize_segment` gives: a market with no
    segment suffix is the whole game. It is not papering over an unrecognised
    key, because the direction this feeds is a REFUSAL -- an undecodable quote
    can only ever lose a segment row, never win one.
    """
    if not quote:
        return "full"
    split = split_segment_market_key(sport, getattr(quote, "market", None))
    return split[0] if split else "full"


def _segment_disagrees(sport: str, row: Mapping[str, Any], quote: Any) -> bool:
    """True when this quote prices a DIFFERENT portion of the game than the row.

    --------------------------------------------------------------------------
    THE MEASUREMENT, 2026-09-06 -- and it is the 2026-08-28 defect on a second
    path
    --------------------------------------------------------------------------

    Production carried, on `/api/board/layer2-shortlist`:

        segment=first5 market=totals line=4.5 side=over   MIL @ CIN (live)
        quote.book_prices['kalshi'] = -669
        venue_basis.reason = "kalshi at 0.870 plus 0.0080 commission
                              against a 7-book consensus"
        consensus_probability = 0.492611   edge_pct = -38.535

    The seven books price the FIRST FIVE at 0.4926, which is right. 0.870 is
    what a WHOLE GAME over 4.5 costs. Replayed through this module on the SHA
    refresh-worker was running, with both contracts in the artifact, the first5
    row bound to `KXMLBTOTAL-26SEP061340MILCIN-4` and reproduced all four
    numbers exactly -- price, consensus, edge and the whole prose string. With
    only the `KXMLBF5TOTAL` contract present the row took NO venue price at all,
    so the "thin first5 market" reading is not merely unlikely, it is
    structurally impossible on this path.

    WHY THE GUARD THAT ALREADY EXISTS DOES NOT COVER THIS. `kalshi_board_join.
    _segments_agree` sits at the two `matches.append` sites of the ORDER path
    (`portfolio_commit` -> `kalshi_ticker_resolver`). The board's PRICE comes
    from here instead, and `apply_venue_quotes_to_grid` -> `quote_key(sport,
    row["market"], side, line)` reads `market` and never `segment` -- though
    the grid row carries both (`book_grid._INSTANCE_FIELDS`). Two joins over
    the same venue, one guarded.

    BOTH ADAPTERS PROTECT THE MIRROR CASE AND NEITHER PROTECTS THIS ONE.
    `polymarket_us_outcome` refuses a segment CONTRACT outright ("A FIRST-
    QUARTER TOTAL IS NOT A GAME TOTAL"), which keeps a segment price off a
    full-game row; `kalshi_outcome` publishes segment contracts under the fused
    spelling, which does the same by accident of the key. Neither stops a
    segment ROW taking a FULL-GAME contract, so this defect spans both venues
    exactly as the 2026-08-28 one did.

    THE SIDE THAT MATTERS IS NOT THE ONE THAT SHOWED. The observed over read
    `edge_pct = -38.5` and ranked nowhere. The UNDER leg of the same contract,
    same replay, reads `+590` American and `edge_pct = +33.9` -- a fabricated
    edge on a row that would rank first. `state_kalshi.md` says it in one line:
    "a mis-keyed join presents as the best line on the board".

    A REFUSAL, NOT A WIDENING. This can only remove a pairing; it cannot create
    one. Binding a first5 row to a real `KXMLBF5TOTAL` contract would need the
    two sides to agree on a key, which is a separate change that stakes money
    and needs its own measurement -- see `state_kalshi.md`
    `[kalshi-segment-on-full-game]` on why the honest route is never a looser
    join.
    """
    return _row_segment(row) != _quote_segment(sport, quote)


def _h2h_alias_keys(
    row: Mapping[str, Any],
    sport: str,
    market: Any,
    side: Any,
    existing: Sequence[str],
) -> list[str]:
    """The CLUB and TOKEN key shapes a moneyline side can ALSO be quoted under.

    ONE VOCABULARY, BOTH PATHS, and it is here because having it in only one of
    them was a live defect. `_candidate_keys` (the `apply_venue_quotes` pass)
    offered the club and token shapes; `apply_venue_quotes_to_grid` offered only
    the ROLE key, because `_ROLE_KEYED_MARKETS` -- which decides whether a
    game-qualified variant is even built -- does not contain `h2h`.

    Kalshi keys a moneyline by the CLUB (`venue_quote_adapters.py`, h2h takes
    `side = subject`), so `mlb|h2h|home` never met `mlb|h2h|new york yankees`.
    MEASURED on production 2026-09-23T23:2x-23:4xZ, MLB:

        GRID_REPRICE   sides_seen=6517  repriced=60      (this path, BEFORE the join)
        VENUE_REPRICE  rows_in=12205    stamped=4315     (the other path, AFTER it)

    The grid pass is the only one whose re-stamped age
    `attach_live_gamelines` can see, so every full-game live MLB row reached the
    join carrying its 206s sportsbook age and was refused
    `quote_older_than_live_pricing_ceiling` against a 120s ceiling -- 61 of 61,
    while Kalshi's own quotes for those fixtures were 22.8s old. The file
    already warned about exactly this shape: "two paths disagreeing about a
    row's identity is a join that works on whichever one you happen to read".

    ADDITIVE BY CONSTRUCTION. The caller keeps its role key FIRST and passes it
    in as `existing`; this only ever appends, and never returns a key the caller
    already holds. Two sibling suites assert `keys[1]`/`keys[2]` by position and
    still hold, because the order here is the order they were written in.

    -- the reasoning below is carried verbatim from `_candidate_keys`, where it
    was written, because it is the safety argument and not commentary --

    No club, no second key -- never a bare team string as a fallback. An
    unresolved name would build a key that matches nothing and hides the fact
    that the row could not be placed.

    A THIRD SHAPE: THE CITY OR NICKNAME ALONE. Kalshi names a moneyline by the
    team and nothing else -- "Texas wins", "Buffalo wins" -- so it publishes
    `h2h|texas` where the board carries "Texas Rangers". Neither of the two keys
    above can meet that: the role key says `home`, and the club key says `texas
    rangers`. Measured 2026-08-25T21:12:14Z, `sources_offered` had kalshi at
    `nfl|h2h|yes` against a board asking `soccer|h2h|real betis` -- every Kalshi
    game line offered under a side the board never asks for.

    AMBIGUOUS TOKENS ARE DROPPED, and that is the whole safety property.
    "chicago" sits inside both "chicago cubs" and "chicago white sox", so on a
    Cubs/White Sox game it names NEITHER side. Guessing which side a shared name
    refers to is a bet on the wrong team half the time, at a price that looks
    confident.

    THE OPPONENT SUBTRACTION BELOW IS NOT THAT PROPERTY, and used to be the only
    thing standing in for it. The candidate set is resolved against the sport's
    WHOLE quote pool, so a token only has to be unique across the sport to be
    safe and being unique within the pair buys nothing. Measured 2026-08-27: a
    Manchester City row offered `soccer|h2h|city`, a key 14 clubs answer to, and
    `real` names 4. Worse, a board team the club map could not resolve fell
    through to a raw string -- "Not A Real Club" offered `mlb|h2h|club`,
    `mlb|h2h|not`, `mlb|h2h|real`.

    `team_name_tokens` enforces both: it resolves through `canonical_team` (no
    raw fallback on this side of the join) and keeps only tokens
    `unambiguous_club_tokens` reports as naming exactly one club in the sport.
    The subtraction stays as a second, narrower check -- it is subsumed, not
    load-bearing, and removing it would change behaviour for no gain.
    """
    return [key for _shape, key in _h2h_alias_keys_shaped(row, sport, market, side, existing)]


# The shape names the instrumentation reports. `role` and `role_game` are built
# by the caller; these two are this helper's.
SHAPE_ROLE = "role"
SHAPE_ROLE_GAME = "role_game"
SHAPE_CLUB = "club"
SHAPE_TOKEN = "token"


def _h2h_alias_keys_shaped(
    row: Mapping[str, Any],
    sport: str,
    market: Any,
    side: Any,
    existing: Sequence[str],
) -> list[tuple[str, str]]:
    """`_h2h_alias_keys`, with each key LABELLED by the shape that produced it.

    WHY THE LABEL EXISTS. `404d2194` added these shapes to the grid re-price and
    measured NO effect, and the counter reached for as the explanation was
    withdrawn (`deploys.md` 2026-09-24 02:06:45Z). Three explanations survive
    and a bare match/no-match count cannot tell them apart:

        the club key matches NOTHING                 -> `present` stays 0
        it matches and something later discards it   -> `present` > 0, `taken` 0
        it matches rows that were never the problem  -> `taken` > 0, live 0

    So the shape is carried to the lookup and counted there, rather than
    inferred afterwards from a total. The club key is emitted first and the
    tokens after, which is the order the caller tries them in.
    """
    from syndicate.features.shared.venue_quote_adapters import (
        quote_key,
        team_name_tokens,
    )

    if str(market or "").strip().lower() != "h2h":
        return []
    if str(side or "").strip().lower() not in {"home", "away"}:
        return []

    out: list[tuple[str, str]] = []
    seen = {str(k) for k in (existing or [])}

    def _add(shape: str, candidate: Any) -> None:
        if candidate is None:
            return
        text = str(candidate)
        if text in seen:
            return
        seen.add(text)
        out.append((shape, text))

    team = row.get(f"{side}_team")
    try:
        from syndicate.features.shared.team_aliases import canonical_team

        club = canonical_team(sport, team)
    except Exception:
        club = None
    if club:
        _add(SHAPE_CLUB, quote_key(sport, market, club, None))

    opponent = "away_team" if side == "home" else "home_team"
    mine = team_name_tokens(sport, team)
    theirs = team_name_tokens(sport, row.get(opponent))
    for token in sorted(mine - theirs):
        _add(SHAPE_TOKEN, quote_key(sport, market, token, None))
    return out


def _team_totals_keyed() -> bool:
    from syndicate.features.shared.venue_quote_adapters import _kalshi_team_totals_on

    return _kalshi_team_totals_on()


def _candidate_keys(row: Mapping[str, Any], sport: str) -> list[str]:
    """Every key shape this row could legitimately be quoted under, in order.

    ONE ROW, MORE THAN ONE VOCABULARY. The board keys a moneyline side by its
    ROLE (`h2h|home`); Polymarket keys it by the CLUB (`h2h|chicago cubs`).
    Both are correct descriptions of the same bet, and measured
    2026-08-25T00:46Z they never met: polymarket_us offered 3,106 quotes and
    won zero of 237 selections while every other counter looked healthy.

    Rather than force one side to adopt the other's words -- which would break
    whichever source already speaks the first -- a row offers both and the
    first hit wins. Additive by construction: the role key is tried FIRST and
    unchanged, so every match that worked before still works, and this can only
    add matches.

    The club key is derived with `canonical_team`, the SAME resolver the
    adapter uses on the venue's outcome name. Two resolvers is how the halves
    of a join end up on different vocabularies; one cannot disagree with
    itself.
    """
    from syndicate.features.shared.venue_quote_adapters import (
        event_game_token,
        game_token,
        prop_quote_key,
        quote_key,
    )

    explicit = row.get("venue_quote_key")
    if explicit:
        return [str(explicit)]

    market = str(row.get("market") or "").strip().lower()
    side = str(row.get("side") or "").strip().lower()
    line = _as_float_or_none(row.get("line"))

    # A PROP'S KEY MUST NAME ITS PLAYER. `market_inventory`'s row contract says
    # `entity` is "player name for props, None for game markets", and this
    # function ignored it -- so every player's anytime-scorer row keyed to the
    # single string `soccer|player_goal_scorer_anytime|yes`, and every
    # 2.5-three-pointer row to `wnba|player_threes|over|2.5`. Rows that share a
    # key are indistinguishable here: the first wins, and the quote it wins
    # describes a different human. `kalshi_board_join` has always keyed props
    # with `normalize_person(subject)`; this is the same shape.
    #
    # RETURNED ALONE, with no player-blind fallback. Falling back would keep
    # exactly the wrong match this exists to remove -- the blind key would still
    # be tried and would still hit someone else's quote.
    if market == "team_totals":
        # ONE CLUB'S POINTS: keyed on game + club role, never a role-blind key (lane portfolio-monitor 2026-12-06).
        from syndicate.features.shared.venue_quote_adapters import _kalshi_team_totals_on, team_total_quote_key

        if _kalshi_team_totals_on():
            team = str(row.get("team") or "").strip().lower()
            role = ("home" if team and team == str(row.get("home_team") or "").strip().lower()
                    else "away" if team and team == str(row.get("away_team") or "").strip().lower() else None)
            game = game_token(sport, row.get("home_team"), row.get("away_team"))
            keyed = team_total_quote_key(sport, side, role, line, game)
            return [keyed] if keyed else []
    entity = row.get("entity") or row.get("player") or row.get("player_name")
    if entity:
        keyed = prop_quote_key(sport, market, entity, side, line)
        # An unnameable player yields NO key. The row goes unmatched and keeps
        # its own age, which is the honest outcome; a blind key here would
        # launder someone else's freshness onto it.
        return [keyed] if keyed else []

    # `#603`. A GAME-QUALIFIED KEY, OFFERED ALONGSIDE THE ROLE KEY.
    #
    # `quotes_for_sport` is a pool scoped to the WHOLE SPORT, so a key with no
    # game term makes every fixture sharing a line ask the same question and
    # take the same answer. Measured on production 2026-08-29: 26 of 28 live
    # Polymarket totals quotes were shared across games, `over 7.5 @ -400` on
    # four at once where COL@ATL was worth ~2% and SD@TB had already won.
    #
    # THE ROLE KEY STAYS FIRST, and that is deliberate rather than incidental.
    # The obvious move is to put the more specific key first, and it was written
    # that way and then reverted: it broke eleven tests, several of which exist
    # to assert precisely that "the role key is tried FIRST and unchanged, so
    # every match that worked before still works". Those tests are right, and
    # ordering buys nothing here anyway -- the match loop REJECTS a quote naming
    # a different fixture and falls through to the next candidate, so a bare-key
    # hit on the wrong game lands on the qualified key on the very next
    # iteration. Same outcome, one fewer invariant broken.
    #
    # WHY NOT DROP THE BARE KEY, the way `prop_quote_key` drops the blind one?
    # A prop key is derived from the row ALONE and either names its player or
    # does not; this one has to agree with the VENUE's idea of the fixture.
    # Dropping the fallback before every adapter emits a qualified key would
    # take venue coverage to zero on sources not yet converted -- today that is
    # everything except Polymarket. The rejection check gets the safety without
    # that cliff.
    keys = [quote_key(sport, market, side, line)]

    # THE CLUB AND TOKEN SHAPES COME FROM `_h2h_alias_keys`, which
    # `apply_venue_quotes_to_grid` also calls. See its docstring: this vocabulary
    # existing HERE and not THERE is what kept every Kalshi moneyline out of the
    # only re-price the live game-line join can see.
    keys.extend(_h2h_alias_keys(row, sport, market, side, keys))

    # APPENDED LAST, so every index above is exactly where it was. Two sibling
    # suites assert `keys[1]`/`keys[2]` by position, and they are asserting a
    # real invariant -- "the role key is tried FIRST and unchanged, so every
    # match that worked before still works". Inserting ahead of them broke
    # eleven tests for no behavioural gain, because the match loop REJECTS a
    # quote naming a different fixture and falls through to the next candidate:
    # a bare hit on the wrong game lands here on the very next iteration.
    # ROLE-KEYED MARKETS ONLY -- and that restriction is the finding, not a
    # convenience.
    #
    # An h2h key already names the game IMPLICITLY: `mlb|h2h|chicago cubs`
    # names a CLUB, and a club plays one game a day, so two fixtures cannot
    # collide on it. Totals and spreads key by ROLE (`over`/`under`,
    # `home`/`away`) and name nothing at all, which is why they collide and
    # h2h does not. That is exactly what production showed on 2026-08-29 --
    # 26 of 28 shared quotes were TOTALS, while the five Polymarket h2h rows
    # each carried a price unique to their game.
    #
    # So qualifying h2h would add a redundant key to every moneyline row and
    # change six assertions for no defect fixed. Scoped to where the collision
    # is real.
    if market in _ROLE_KEYED_MARKETS:
        # `#603` NCAAF. The club-pair token is unbuildable where `canonical_team`
        # resolves nothing -- `_alias_map("ncaaf")` has 0 entries -- so fall back
        # to OUR OWN event id, which is the one identity both halves can agree on
        # without a club vocabulary. Club-pair FIRST, so every sport that works
        # today keeps exactly the key it has.
        game = game_token(sport, row.get("home_team"), row.get("away_team")) or event_game_token(
            row.get("event_id")
        )
        if game:
            qualified = quote_key(sport, market, side, line, game)
            if qualified not in keys:
                keys.append(qualified)
    return keys


def _offered_overlap(
    by_sport: Mapping[str, Mapping[str, Any]],
    wanted_by_sport: Mapping[str, set[str]],
) -> dict[str, dict[str, dict[str, int]]]:
    """Per sport and source: how many keys it offered, and how many of those the
    board actually asked for.

    `wanted_overlap: 0` alongside a healthy `offered` is a COVERAGE statement --
    this source is quoting bets nobody on the board is holding. A non-zero
    overlap with zero selections is the opposite: the right bets, lost on
    freshness or to a rival source. `by_source` reports what was offered and
    `selected_by_source_by_sport` what was won; without this, the gap between
    them had two explanations and no way to choose.
    """
    out: dict[str, dict[str, dict[str, int]]] = {}
    for sport, payload in (by_sport or {}).items():
        wanted = wanted_by_sport.get(sport) or set()
        per_source: dict[str, set[str]] = {}
        for key, quote in ((payload or {}).get("quotes") or {}).items():
            source = getattr(quote, "source", None)
            if source:
                per_source.setdefault(str(source), set()).add(str(key))
        if per_source:
            out[sport] = {
                source: {"offered": len(keys), "wanted_overlap": len(keys & wanted)}
                for source, keys in sorted(per_source.items())
            }
    return out


def _offered_sample(by_sport: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """A few keys each source actually published, per sport.

    Read from the SOURCE's own quotes rather than reconstructed, because a
    reconstruction would be built from the same assumption the mismatch is
    hiding in and would agree with itself.
    """
    sample: dict[str, Any] = {}
    for sport, payload in (by_sport or {}).items():
        per_source_keys: dict[str, list[str]] = {}
        for key, quote in (payload.get("quotes") or {}).items():
            source = getattr(quote, "source", "?")
            bucket = per_source_keys.setdefault(str(source), [])
            if len(bucket) < _OFFERED_SAMPLE_LIMIT:
                bucket.append(str(key))
        if per_source_keys:
            sample[sport] = per_source_keys
    return sample


def _as_float_or_none(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _iso(epoch: float) -> str:
    import datetime

    return datetime.datetime.fromtimestamp(float(epoch), datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def _default_adapters(
    games: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Callable[[str, str], SourceOutcome]]:
    """The registry. `games` is BOUND IN rather than added to the call signature.

    `#603`, Kalshi half. A Kalshi ticker names its event as a run-together club
    blob (`KXMLBTOTAL-26AUG291610SDTB-14` -> `SDTB`), and
    `event_blob_from_ticker`'s docstring is explicit that it must NOT be split
    into two codes here: club codes vary in length, nothing in the string says
    where the boundary is, and "a wrong split pairs a bet with the wrong game,
    which is the one failure this whole module is built to prevent".
    `match_event_blob` inverts it -- it tries every legal split and CHECKS each
    against our own schedule -- so naming a Kalshi quote's game needs that
    schedule.

    Adapters are called `adapter(sport, date)` and the registry is injectable
    (tests substitute it), so widening the call signature would break every
    adapter and every injection site. Binding the schedule into the one adapter
    that needs it keeps the contract intact: an adapter that takes no `games`
    is registered unchanged, and a caller that passes none gets exactly today's
    behaviour.
    """
    from functools import partial

    from syndicate.features.shared import venue_quote_adapters as adapters

    return {
        "kalshi": partial(adapters.kalshi_outcome, games=games) if games else adapters.kalshi_outcome,
        "polymarket_us": (
            partial(adapters.polymarket_us_outcome, games=games)
            if games
            else adapters.polymarket_us_outcome
        ),
        "novig": adapters.novig_outcome,
        "oddsapi": adapters.oddsapi_outcome,
        "oddsapi_props": adapters.oddsapi_props_outcome,
    }


# The board's book name for each live-quoting venue. `book_shortlist`
# DEFAULT_BOOKS carries "polymarket", the adapter's source is "polymarket_us",
# and a row whose bookmaker is not in that list is DROPPED as
# `no_bettable_book`. Mapped explicitly so a venue-priced row survives the
# bettable-book filter it is genuinely bettable at.
_VENUE_BOOK_NAME: dict[str, str] = {
    "kalshi": "kalshi",
    "polymarket_us": "polymarket",
}


def apply_venue_quotes_to_grid(
    grid: Sequence[Mapping[str, Any]],
    sport: str,
    selected_date: str,
    *,
    collected: Mapping[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Re-price a sport's GRID from the venues, BEFORE the lane gate runs.

    --------------------------------------------------------------------------
    WHY THIS EXISTS RATHER THAN `apply_venue_quotes` ALONE
    --------------------------------------------------------------------------

    The ordering was backwards, and no amount of stamping downstream could fix
    it (measured 2026-08-25):

        line 498   result = build_layer2_rows(grid, ...)   <- opportunity_gate
        line 634   apply_venue_quotes(opportunities, ...)  <- venue reprice

    `build_layer2_rows` applies the gate and returns only the SURVIVORS as
    `opportunities`. The reprice then ran on that survivor list, so a row the
    gate had already killed could never be rescued by a venue price. The lane
    was decided before the venue quote was ever stamped.

    That is why `VENUE_REPRICE sports=['nfl','soccer']` never listed mlb or
    wnba, and why `rows_in=4296` did not move across five consecutive builds:
    the only rows reaching the reprice were the pregame sports that survived.

        03:13:38  mlb(...priced=1390, opps=0, lanes={'dead': 1302})
        03:34:16  mlb(...priced=1390, opps=0, lanes={'dead': 1302})

    Byte-identical across the book-clock fix, because the rows it fixed no
    longer existed by the time it ran.

    --------------------------------------------------------------------------
    PRICE AND AGE MOVE TOGETHER, OR NEITHER MOVES
    --------------------------------------------------------------------------

    This replaces the side's PRICE, BOOKMAKER and AGE from the same quote. It
    deliberately does NOT refresh the age alone: a stale price wearing a fresh
    timestamp is exactly the laundering `opportunity_gate`'s live-market clock
    exists to catch, and it would be worse than the empty board -- it defeats
    the check instead of passing it.

    Because price and book move together, the row becomes genuinely
    venue-priced: `kalshi` and `polymarket` are both in
    `book_shortlist.DEFAULT_BOOKS`, so it stays bettable, EV is computed on the
    number we would actually take, and settlement grades against that same
    number.

    ONLY LIVE-QUOTING VENUES. OddsAPI is excluded for the reason stated on
    `_LIVE_QUOTING_VENUES`: an aggregator shard is a periodic capture, not an
    observation of the market moving.

    ONLY WHEN THE VENUE IS FRESHER. `min()` on the age and a strict improvement
    check mean this can never age a side UP or replace a genuinely fresher book
    price with an older venue one.
    """
    from syndicate.features.shared.venue_quote_adapters import quote_key

    sport_slug = str(sport or "").strip().lower()
    # `#603`. THE SCHEDULE COMES FROM THE GRID ITSELF.
    #
    # This path -- not `apply_venue_quotes` -- is the one that actually runs on
    # the board build (`GRID_REPRICE` fires every cycle; `VENUE_REPRICE` did not
    # appear in 45 minutes of production logs), and it is the one whose
    # `_reprice_live_benchmark` writes `cells[book][side]` -> `book_prices`.
    # The whole first cut of `#603` landed on the other function and was
    # therefore INERT on the only path that produces the defect.
    #
    # Grid rows carry `event_id`/`home_team`/`away_team` (`book_grid.py:573,
    # 581-582`), so the fixture list is derivable here without widening the
    # caller's signature -- `layer2_shortlist.py` belongs to another lane.
    grid_games = _distinct_games(grid or [], sport_slug)
    if collected is not None:
        payload = collected
    elif grid_games:
        payload = collect_quotes(sport_slug, selected_date, now=now, games=grid_games)
    else:
        payload = collect_quotes(sport_slug, selected_date, now=now)
    quotes = (payload or {}).get("quotes") or {}
    repriced = 0
    sides_seen = 0
    cross_game_rejected = 0
    cross_date_rejected = 0
    cross_date_counts: dict[str, int] = {}
    ambiguous_unnamed_rejected = 0
    grid_claimants: dict[str, set[str]] | None = None
    # `#764`: live-venue quotes naming NO game on a totals/spreads key, and the
    # contracts behind them, bounded. Counted whether or not refused.
    unnamed_role_key_detected = 0
    unnamed_role_key_sample: list[str] = []
    grid_dh_ranks, grid_dh_unrankable = _doubleheader_ranks_for(
        [row for row in (grid or []) if isinstance(row, Mapping)], sport_slug
    )
    grid_dh_counts = {"qualified": 0, "unrankable": 0}
    # THE DEFECT'S OWN SIZE. `_detected` rather than `_rejected`: with
    # `_SEGMENT_REFUSAL_ENABLED` False these pairings are counted and still
    # used, which is the measuring stage. See `_segment_disagrees`.
    segment_mismatch_detected = 0
    segment_mismatch_sample: list[str] = []
    # WHICH CONTRACT ACTUALLY PRICED THE BOARD, by venue and series. The board
    # row cannot answer this -- `layer2_board`'s quote projection copies a
    # fixed field list and `venue_ref` is not in it -- so on 2026-09-06 the
    # only way to name the contract behind a price was to replay the join.
    matched_series: dict[str, int] = {}
    venue_basis_rows = 0
    # `#S6a`. HOW MUCH OF THE KALSHI BOOK IS ACTUALLY PRICED, versus how much
    # is still paying the assumed full rate. `fee_is_upper_bound` used to be
    # stamped on 100% of Kalshi rows, which made it a constant and therefore
    # useless as an instrument; once the multiplier is resolved per series its
    # RATE becomes the coverage number -- unresolved/(resolved+unresolved) is
    # the share of the book whose fee is still only a bound.
    # `fee_unresolved_series` names WHICH series, because a count says how big
    # a hole is and never what shape it has, and the repair for a non-zero
    # here is one line in `venue_fees.KALSHI_SERIES_FEE_MULTIPLIERS` after
    # re-running `scripts/read_kalshi_fee_params.py`.
    fee_multiplier_resolved = 0
    fee_multiplier_unresolved = 0
    fee_unresolved_series: dict[str, int] = {}
    live_venue_ages: list[float] = []
    live_venue_ages_by_source: dict[str, list[float]] = {}
    by_source: dict[str, int] = {}

    # WHICH KEY SHAPE DID WHAT, and why this is counted rather than reasoned
    # about. `404d2194` added the club/token shapes to this path and measured no
    # effect; the counter reached for as the explanation was withdrawn
    # (`deploys.md` 2026-09-24 02:06:45Z), leaving three live explanations that a
    # match/no-match total cannot separate:
    #
    #   offered > 0, present == 0        the shape matches NOTHING in the pool
    #   present > 0, taken == 0          it matches and a GUARD discards it
    #   taken > 0, repriced == 0         it wins and the row keeps its book age
    #
    # Each event is counted twice -- once overall and once restricted to LIVE
    # rows -- because the live full-game rows are the only population the
    # game-line join's staleness refusal is about, and a healthy overall number
    # said nothing about them last time. A rate needs both, so both are printed.
    venue_key_shape: dict[str, dict[str, int]] = {}

    def _shape_note(shape: Any, event: str, *, live: bool = False) -> None:
        bucket = venue_key_shape.setdefault(str(shape or "unknown"), {})
        bucket[event] = bucket.get(event, 0) + 1
        if live:
            key = f"live_{event}"
            bucket[key] = bucket.get(key, 0) + 1

    benchmark_rows = 0
    benchmark_skipped: dict[str, int] = {}

    for row in grid or []:
        if not isinstance(row, Mapping):
            continue
        best = row.get("best")
        if not isinstance(best, dict):
            continue
        market = row.get("market")
        line = _as_float_or_none(row.get("line"))
        side_names = [str(side) for side in (row.get("sides") or [])]
        # Resolved for every side BEFORE anything is written, because the
        # benchmark rewrite below is all-or-nothing per row and cannot be
        # decided one side at a time.
        venue_quotes: dict[str, Any] = {}
        # Which key SHAPE won each side's lookup, so the second loop below can
        # attribute its own drops to the shape that got there.
        venue_quote_shapes: dict[str, str] = {}
        # The freshest venue age that actually repriced a side on THIS row, held
        # until after `_reprice_live_benchmark` has read the old row age. None
        # means no side was repriced and the row's clocks must not move.
        _row_venue_age: float | None = None
        # `#603`. The BARE key first -- unchanged, so every match that works
        # today still works -- then the game-qualified one, and a quote naming a
        # DIFFERENT fixture is refused however well its key matched. Same order
        # and same rule as `_candidate_keys`, via the same two helpers, because
        # two paths disagreeing about a row's identity is a join that works on
        # whichever one you happen to read.
        row_game = _row_game_token(row, sport_slug)
        # `#603` second pass: how many GAMES could claim each bare key. Computed
        # once for the sport, not per row -- see `_key_claimants`.
        if grid_claimants is None:
            grid_claimants = _key_claimants(grid, sport_slug)
        # Same vocabulary and same source of truth as `_reprice_live_benchmark`
        # below, read once per row rather than per side so the two cannot
        # disagree about whether a game has started.
        _row_game_state = row.get("game")
        row_is_live = (
            str((_row_game_state or {}).get("state") or "").strip().lower() in _LIVE_STATES
            if isinstance(_row_game_state, Mapping)
            else False
        )
        role_keyed = str(market or "").strip().lower() in _ROLE_KEYED_MARKETS
        for side_key in side_names:
            shaped = [(SHAPE_ROLE, str(quote_key(sport_slug, market, side_key, line)))]
            if role_keyed and row_game:
                shaped.append(
                    (SHAPE_ROLE_GAME, str(quote_key(sport_slug, market, side_key, line, row_game)))
                )
            # THE MONEYLINE'S CLUB AND TOKEN SHAPES -- the same vocabulary
            # `_candidate_keys` has always offered, and the reason this pass
            # could not see a single Kalshi moneyline. `_ROLE_KEYED_MARKETS`
            # excludes `h2h`, so neither line above ever leaves the role key,
            # while Kalshi publishes `mlb|h2h|<club>`. Appended AFTER the role
            # keys, so every match that worked here before still resolves first
            # and this can only add matches. See `_h2h_alias_keys`.
            shaped.extend(
                _h2h_alias_keys_shaped(
                    row, sport_slug, market, side_key, [k for _s, k in shaped]
                )
            )
            if str(market or "").strip().lower() == "team_totals":
                # ONLY the game + club-role key (see `_candidate_keys`): the role key above names no club.
                _tt_keys = _candidate_keys({**row, "side": side_key}, sport_slug)
                shaped = [(SHAPE_ROLE_GAME, k) for k in _tt_keys] if _team_totals_keyed() else []
            candidates, _dh_outcome = _keys_for_half(
                [k for _s, k in shaped], row, grid_dh_ranks, grid_dh_unrankable
            )
            # `_keys_for_half` maps 1:1 or returns [] (an unrankable
            # doubleheader half, which may match nothing at all), so the shape
            # labels stay aligned by position.
            shapes = [s for s, _k in shaped] if candidates else []
            for _shape in shapes:
                _shape_note(_shape, "offered", live=row_is_live)
            if _dh_outcome:
                grid_dh_counts[_dh_outcome] += 1
            quote = None
            quote_shape = None
            for candidate, _shape in zip(candidates, shapes):
                found = quotes.get(candidate)
                if found is None:
                    continue
                # THE KEY EXISTS IN THE POOL. Counted BEFORE any guard runs,
                # because "no quote is published under this shape" and "one is
                # and we threw it away" are the two hypotheses this whole
                # instrument exists to separate.
                _shape_note(_shape, "present", live=row_is_live)
                if _quote_is_for_another_game(found, row_game):
                    cross_game_rejected += 1
                    _shape_note(_shape, "refused_cross_game", live=row_is_live)
                    continue
                # Same rule as the candidate path: the venue's contract id is
                # dated for another day. See `_quote_is_for_another_date`.
                if _quote_is_for_another_date(found, row, cross_date_counts):
                    cross_date_rejected += 1
                    _shape_note(_shape, "refused_cross_date", live=row_is_live)
                    continue
                # `#603` second pass. A quote that names NO game may only answer
                # a key that exactly ONE game claims. Measured: the first pass
                # rejected 0 of these while 73% of verdict rows were served by a
                # ref answering more than one fixture.
                if _unconfirmed_on_a_contested_key(
                    found, row_game, candidate, grid_claimants
                ):
                    ambiguous_unnamed_rejected += 1
                    _shape_note(_shape, "refused_ambiguous", live=row_is_live)
                    continue
                # `#764`. The check above counts the GRID's games only, and a
                # live venue lists games the grid does not carry. A quote that
                # names no game on a role key (`sport|totals|over|162.5`) may be
                # any of them: measured 26 of 26 such sides another game's.
                if _unnamed_venue_quote_on_a_role_key(found, market):
                    unnamed_role_key_detected += 1
                    _ref = str(getattr(found, "venue_ref", None) or "?")
                    if len(unnamed_role_key_sample) < 5 and _ref not in unnamed_role_key_sample:
                        unnamed_role_key_sample.append(_ref)
                    if _UNNAMED_ROLE_KEY_REFUSAL_ENABLED:
                        _shape_note(_shape, "refused_unnamed_role_key", live=row_is_live)
                        continue
                # THE GUARD THIS PATH NEVER HAD. `quote_key` above is built
                # from `market` alone, while the grid row carries `segment`
                # beside it (`book_grid._INSTANCE_FIELDS`) -- so a `first5`
                # row and a full-game row ask the identical question and take
                # the identical answer. Measured on production 2026-09-06 and
                # reproduced exactly; see `_segment_disagrees`.
                if _segment_disagrees(sport_slug, row, found):
                    segment_mismatch_detected += 1
                    _note_segment_mismatch(
                        segment_mismatch_sample, sport_slug, row, found
                    )
                    if _SEGMENT_REFUSAL_ENABLED:
                        _shape_note(_shape, "refused_segment", live=row_is_live)
                        continue
                quote = found
                quote_shape = _shape
                _shape_note(_shape, "taken", live=row_is_live)
                break
            if quote is None or quote.source not in _LIVE_QUOTING_VENUES:
                # TAKEN AND THEN DROPPED ANYWAY. The shape won the lookup and
                # the row still keeps its book price, so this is the third
                # hypothesis' home: a match that changes nothing.
                if quote is not None and quote_shape is not None:
                    _shape_note(quote_shape, "dropped_not_live_venue", live=row_is_live)
                continue
            if quote.american is None:
                # No price is not a reprice. Refreshing the clock here would be
                # the age-only laundering this function refuses.
                if quote_shape is not None:
                    _shape_note(quote_shape, "dropped_no_price", live=row_is_live)
                continue
            venue_quotes[side_key] = quote
            if quote_shape is not None:
                venue_quote_shapes[side_key] = quote_shape

        for side_key in side_names:
            side_best = best.get(side_key)
            if not isinstance(side_best, dict):
                continue
            sides_seen += 1
            quote = venue_quotes.get(side_key)
            if quote is None:
                continue
            venue_age = quote.age_seconds(now=now)

            # THE VENUE-BASIS VERDICT -- and it MUST be computed HERE, above the
            # two writes below. Not stylistic; the ordering is the correctness.
            #
            # 1. The block below overwrites `side_best["age_seconds"]` with the
            #    VENUE's age. Read after it, the anchor-vintage guard would be
            #    handed the venue's own freshness as though it were the books',
            #    and a two-hour-old pregame consensus would sail through the one
            #    guard written to catch it.
            # 2. `_reprice_live_benchmark`, further down, deliberately SETS
            #    SUPERSEDED BOOKS ASIDE in `cells`/`consensus` so the venue does
            #    not get median-averaged with pregame prices. After it runs, on
            #    exactly the rows where it succeeds, there is no independent book
            #    consensus left to compare against -- the comparison would be the
            #    venue against itself.
            #
            # So the only moment both halves exist is this one.
            if _venue_basis_edge is not None:
                _kalshi_multiplier = _resolved_kalshi_fee_multiplier(quote)
                side_best["venue_basis"] = _venue_basis_edge(
                    side_best,
                    venue=_VENUE_BASIS_NAME.get(quote.source, quote.source),
                    venue_price=quote.american,
                    venue_quote_age_seconds=venue_age,
                    venue_game_token=quote.game,
                    row_game_token=row_game,
                    # The BOOK's age, still unmodified at this point. See (1).
                    book_quote_age_seconds=side_best.get("age_seconds"),
                    # RESOLVED FROM THE SERIES ON THE ROW. `#S6a`.
                    #
                    # This argument was an unconditional `None` until
                    # 2026-09-09, so every Kalshi row was priced at the FULL
                    # rate while every MLB game/total/spread series and every
                    # batter-prop series is HALF. Measured on the 2026-09-09
                    # 12:30Z board over 212 paired MLB prop rows: median net
                    # hold 5.09% assumed against 3.55% true -- 1.64 points of
                    # hold that came from the assumption, not from the venue.
                    #
                    # The ticker was already on the row (`quote.venue_ref`,
                    # 257 of 279 rows) and the table was already written down
                    # in `venue_fees`; only the wire between them was missing.
                    #
                    # None still means UNKNOWN, and unknown still means full
                    # rate plus `fee_is_upper_bound`. See
                    # `_resolved_kalshi_fee_multiplier` for why that asymmetry
                    # is not a wash.
                    kalshi_fee_multiplier=_kalshi_multiplier,
                    is_live=row_is_live,
                ).as_payload()
                if side_best["venue_basis"].get("displayable"):
                    venue_basis_rows += 1
                # COUNTED OFF THE EMITTED PAYLOAD, NOT OFF THE INPUT. `#S6a`.
                #
                # `_kalshi_multiplier` is what this function CHOSE;
                # `fee_is_upper_bound` is what the row actually GOT. Counting
                # the first would let this instrument report full coverage
                # while the argument sat unwired -- which is exactly the state
                # the line exists to detect, and it was verified by breaking
                # the wire and watching a payload-based counter follow while an
                # input-based one did not.
                if quote.source == "kalshi":
                    if side_best["venue_basis"].get("fee_is_upper_bound"):
                        fee_multiplier_unresolved += 1
                        _series = str(
                            getattr(quote, "venue_ref", None) or ""
                        ).split("-", 1)[0].strip().upper()
                        fee_unresolved_series[_series or "(no venue_ref)"] = (
                            fee_unresolved_series.get(_series or "(no venue_ref)", 0) + 1
                        )
                    else:
                        fee_multiplier_resolved += 1

            # THE VENUE-QUOTE AGE DISTRIBUTION, UNCENSORED.
            #
            # Collected for EVERY live-row venue quote considered, passing or
            # failing. That is the point: the only ages visible anywhere else
            # are the ones that FAILED, because a refusal prints its age and a
            # pass prints nothing. Reading the cadence off refusals samples
            # exclusively from the slow tail and would justify almost any
            # ceiling you already believed.
            #
            # Measured 2026-08-30 16:57Z, and why this exists: the first live
            # venue-basis reading refused 2 of 6 rows at 64s against a 45s
            # ceiling and 0 of 6 reached the arithmetic. 45s was never a
            # measurement -- `venue_basis_edge` says so in its own docstring --
            # and n=2 from the censored side is not evidence to move a live
            # guard with. This line is.
            if row_is_live:
                live_venue_ages.append(float(venue_age))
                live_venue_ages_by_source.setdefault(quote.source, []).append(
                    float(venue_age)
                )

            existing_age = _as_float_or_none(side_best.get("age_seconds"))
            if existing_age is not None and existing_age <= venue_age:
                # The book really is fresher. Leave it entirely alone.
                #
                # THE THIRD HYPOTHESIS' HOME, and the one a match/no-match count
                # cannot see: the shape won its lookup, the quote had a price,
                # and the row still keeps the book's age -- so the live
                # game-line join downstream still sees the stale number.
                _shape_note(
                    venue_quote_shapes.get(side_key) or "unknown",
                    "dropped_book_fresher",
                    live=row_is_live,
                )
                continue
            side_best["price"] = int(quote.american)
            side_best["bookmaker"] = _VENUE_BOOK_NAME.get(quote.source, quote.source)
            side_best["age_seconds"] = venue_age
            side_best["seen_age_seconds"] = venue_age
            side_best["price_source"] = quote.source
            if quote.venue_ref:
                side_best["venue_ref"] = quote.venue_ref
            # THE MATCH RECORD. Counted by (venue, series, row segment) rather
            # than logged per row: 125 repriced sides is a wall of text, and
            # the question people actually ask -- "did a segment row take a
            # full-game contract" -- is answered by the grouping, not by the
            # rows. `KXMLBTOTAL-26SEP061340MILCIN-4` -> `KXMLBTOTAL`.
            _bump_matched_series(matched_series, sport_slug, row, quote)

            # THE ROW'S OWN CLOCKS, NOT JUST THE SIDE'S -- and this is the whole
            # reason a venue reprice never reached the live game-line join.
            #
            # `book_grid` writes TWO ages per row: `age_seconds` at row level
            # (`book_grid.py:861`, from the newest observation at BUILD time) and
            # `seen_age_seconds` at row level, explicitly a MIN across cells --
            # "the row's freshest observation, not an average that no book
            # actually offers". Everything above this line updates only
            # `best[side]`, so the row kept the sportsbook's build-time age
            # forever.
            #
            # `attach_live_gamelines` gates on the ROW:
            # `quote_age_verdict(row.get("age_seconds"), ...)`
            # (`live_gameline_join.py:1709`). So the freshness landed on the grid
            # and never reached the gate.
            #
            # MEASURED on a full live MLB slate 2026-09-24T19:25:20Z:
            # `VENUE_KEY_SHAPE` reported **49 live sides repriced** of 114 that
            # found a venue quote, while `LIVE_GAMELINE_JOIN` in the SAME build
            # reported `considered=292 priceable=0` with **59 stale of 59
            # full-game rows** -- 100%, unchanged, with the fresh prices sitting
            # one level down.
            #
            # MIN, NEVER MAX. A repriced side can only make the row's freshest
            # observation younger; it must never age a row UP, or a single stale
            # venue quote would launder a row that a fresher book had already
            # made current. That is the same direction `book_grid`'s own `min()`
            # takes, so this preserves the field's definition rather than
            # inventing a second one.
            #
            # ACCUMULATED HERE, WRITTEN AFTER THE BENCHMARK REWRITE, and the
            # ordering is the correctness -- writing it here broke
            # `_reprice_live_benchmark` outright. That function reads the SAME
            # row field as ITS notion of "the existing benchmark's age"
            # (`existing_age <= venue_age -> existing_benchmark_is_fresher`), so
            # lowering it first made every live row refuse its own benchmark
            # rewrite: `benchmark_rows` went 1 -> 0 and five tests failed. The
            # row-level `age_seconds` is doing DOUBLE DUTY -- `book_grid`'s
            # "freshest observation on this row" and the benchmark's "how old is
            # the thing I am replacing" -- and only one of those may be updated
            # before the other has read it.
            if _row_venue_age is None or venue_age < _row_venue_age:
                _row_venue_age = venue_age

            repriced += 1
            # THE ONLY EVENT THAT MEANS THE AGE ACTUALLY MOVED. Every other
            # counter above is a way of not getting here.
            _shape_note(
                venue_quote_shapes.get(side_key) or "unknown",
                "repriced",
                live=row_is_live,
            )
            by_source[quote.source] = by_source.get(quote.source, 0) + 1

        outcome = _reprice_live_benchmark(
            row, side_names, venue_quotes, now=now
        )
        if outcome == "repriced":
            benchmark_rows += 1
        elif outcome:
            benchmark_skipped[outcome] = benchmark_skipped.get(outcome, 0) + 1

        # THE ROW'S OWN CLOCKS, LAST -- after `_reprice_live_benchmark` has read
        # the OLD `age_seconds` as the age of the benchmark it is replacing.
        #
        # This is the write that makes a venue reprice visible to
        # `attach_live_gamelines`, which gates on `row.get("age_seconds")`
        # (`live_gameline_join.py:1709`), not on `best[side]`. Without it the
        # fresh price landed on the grid and the gate went on reading the
        # sportsbook's build-time age -- measured on a full live MLB slate
        # 2026-09-24T19:25:20Z as 49 live sides repriced against 59 stale of 59
        # full-game rows in the SAME build.
        if _row_venue_age is not None and isinstance(row, dict):
            for _clock in ("age_seconds", "seen_age_seconds"):
                _existing = _as_float_or_none(row.get(_clock))
                if _existing is None or _row_venue_age < _existing:
                    row[_clock] = _row_venue_age

    # THE CADENCE, PRINTED WITH ITS DENOMINATOR AND ITS TAIL.
    #
    # Percentiles rather than a mean: a cadence is a step function with a long
    # tail, and a mean sits in a gap no quote ever lands in. `would_pass` states
    # what the CURRENT ceiling does to this population, so the cost of the bar
    # is readable beside the distribution that should set it -- and a later
    # change can be justified by a shift HERE rather than by whether edges
    # appeared, which is the only honest way to move a live guard.
    if live_venue_ages:
        _sorted = sorted(live_venue_ages)

        def _pct(fraction):
            index = min(
                len(_sorted) - 1, max(0, int(round(fraction * (len(_sorted) - 1))))
            )
            return round(_sorted[index], 1)

        _ceiling = _venue_freshness_ceiling()
        _pass = sum(1 for age in _sorted if age <= _ceiling)
        _by_src = {k: len(v) for k, v in sorted(live_venue_ages_by_source.items())}
        print(
            "[venue_quote_fanin] VENUE_QUOTE_AGE"
            f" sport={sport_slug} n={len(_sorted)}"
            f" min={_pct(0.0)} p25={_pct(0.25)} p50={_pct(0.5)}"
            f" p75={_pct(0.75)} p90={_pct(0.9)} max={_pct(1.0)}"
            f" ceiling={_ceiling} would_pass={_pass}/{len(_sorted)}"
            f" by_source={_by_src}"
            " -- UNCENSORED: every live-row venue quote, passing and failing."
            " Set the ceiling from THIS, never from refusal ages (slow tail only)",
            flush=True,
        )

    # A COUNTER NOTHING PRINTS IS NOT AN INSTRUMENT. `cross_game_rejected`'s
    # first version lived only in a return value nothing read, which made the
    # mechanism unreadable in production -- on file five times in this repo.
    # Printed UNCONDITIONALLY, including the zero: this module's whole hazard is
    # that "no live venue edges exist" and "the comparison never ran" look
    # identical, and only the denominator tells them apart.
    print(
        "[venue_quote_fanin] VENUE_BASIS"
        f" sport={sport_slug} displayable={venue_basis_rows} sides_seen={sides_seen}"
        " -- in-play exchange vs book consensus, net of venue fee; DISPLAY ONLY",
        flush=True,
    )

    # UNCONDITIONAL, INCLUDING THE ZERO, AND WITH ITS DENOMINATOR. `#S6a`.
    # `resolved` and `upper_bound` sum to the Kalshi rows the comparison saw,
    # so this line separates three states a single counter cannot: the fee
    # table covers the book, the table has a hole (`series=` names it), and
    # the comparison never ran at all (both zero, which is NOT coverage).
    _kalshi_fee_rows = fee_multiplier_resolved + fee_multiplier_unresolved
    print(
        "[venue_quote_fanin] KALSHI_FEE_MULTIPLIER"
        f" sport={sport_slug} resolved={fee_multiplier_resolved}"
        f" upper_bound={fee_multiplier_unresolved} kalshi_rows={_kalshi_fee_rows}"
        f" unmapped={dict(sorted(fee_unresolved_series.items()))}"
        " -- resolved reads the DECLARED per-series rate"
        " (`venue_fees.KALSHI_SERIES_FEE_MULTIPLIERS`); upper_bound is still"
        " assuming the FULL rate and is stamped `fee_is_upper_bound`."
        " upper_bound/kalshi_rows IS the unmapped share of the book",
        flush=True,
    )

    # UNCONDITIONAL, including the zero, and WITH ITS DENOMINATOR. A guard whose
    # only evidence is a counter nobody prints is how the first `#603` pass came
    # to look like it was working while rejecting nothing.
    # WHICH KEY SHAPE DID WHAT. Printed UNCONDITIONALLY, including the all-zero
    # case, for the reason the line below it already states: a counter nobody
    # prints is how a mechanism comes to look like it is working.
    #
    # Read it as a funnel per shape, and the LIVE numbers are the ones that
    # matter -- `live_offered -> live_present -> live_taken -> live_repriced`.
    # The first gap that is total tells you which of the three explanations is
    # true. `repriced` is the only event that means the row's AGE moved, which
    # is the thing `attach_live_gamelines` reads.
    print(
        f"[venue_quote_fanin] VENUE_KEY_SHAPE sport={sport_slug}"
        f" sides_seen={sides_seen} shapes={dict(sorted(venue_key_shape.items()))}"
        " -- per key shape: offered->present->taken->repriced, and `live_*` for"
        " rows on a game in progress. present==0 means the shape matches"
        " nothing; taken==0 with present>0 means a guard discards it;"
        " repriced==0 with taken>0 means the book was still fresher",
        flush=True,
    )

    print(
        "[venue_quote_fanin] AMBIGUOUS_UNNAMED_REJECTED"
        f" sport={sport_slug} count={ambiguous_unnamed_rejected} sides_seen={sides_seen}"
        f" keys={len(grid_claimants or {})}"
        " -- unnamed venue quotes refused for a key >1 game claims (#603)",
        flush=True,
    )

    # `#764`. UNCONDITIONAL, INCLUDING THE ZERO, with the contracts named.
    print(
        "[venue_quote_fanin] UNNAMED_ROLE_KEY_GRID"
        f" sport={sport_slug} count={unnamed_role_key_detected} sides_seen={sides_seen}"
        f" sample={unnamed_role_key_sample} refusing={_UNNAMED_ROLE_KEY_REFUSAL_ENABLED}"
        " -- live-venue quotes naming NO game on a totals/spreads key (#764);"
        " refusing=False means counted and still used",
        flush=True,
    )

    if cross_game_rejected:
        print(
            "[venue_quote_fanin] CROSS_GAME_REJECTED_GRID"
            f" sport={sport_slug} count={cross_game_rejected} sides_seen={sides_seen}"
            " -- venue quotes refused for naming a DIFFERENT fixture (#603)",
            flush=True,
        )

    # UNCONDITIONAL, INCLUDING THE ZERO, with its denominator.
    print(
        "[venue_quote_fanin] CROSS_DATE_REJECTED_GRID"
        f" sport={sport_slug} count={cross_date_rejected} sides_seen={sides_seen}"
        f" placeholder_accepted={cross_date_counts.get('placeholder_accepted', 0)}"
        " -- venue quotes refused because the contract id is dated for another day",
        flush=True,
    )

    # UNCONDITIONAL, INCLUDING THE ZERO. This is the line that would have
    # settled 2026-09-06 in one reading instead of a replay: `count` is the
    # defect's size, `sample` is its shape, and `matched=` names the series
    # every SURVIVING reprice came from, with the board row's own segment
    # beside it. A `full5:KXMLBTOTAL` pairing in `matched` would mean the guard
    # is wired and still letting one through.
    print(
        "[venue_quote_fanin] SEGMENT_MISMATCH_GRID"
        f" sport={sport_slug} count={segment_mismatch_detected}"
        f" sides_seen={sides_seen} repriced={repriced}"
        f" matched={dict(sorted(matched_series.items()))}"
        f" sample={segment_mismatch_sample} refusing={_SEGMENT_REFUSAL_ENABLED}"
        " -- venue quotes pricing a DIFFERENT portion of the game."
        " refusing=False means COUNTED AND STILL USED: `count` is the defect's"
        " size, not its repair. `matched` is <row segment>|<venue>|<series> for"
        " every reprice that landed, so a `first5|kalshi|KXMLBTOTAL` entry there"
        " IS the mis-binding, named",
        flush=True,
    )

    return {
        "sport": sport_slug,
        "sides_seen": sides_seen,
        "repriced": repriced,
        "segment_mismatch_detected": segment_mismatch_detected,
        "segment_refusal_enabled": _SEGMENT_REFUSAL_ENABLED,
        "segment_mismatch_sample": list(segment_mismatch_sample),
        "matched_series": dict(sorted(matched_series.items())),
        # `#603`. Reported so a zero is attributable and a non-zero is legible.
        # The first version of this counter existed only in a return value that
        # NOTHING printed, which made the mechanism unreadable in production --
        # the instrument-blindness failure this repo has on file five times.
        "cross_game_rejected": cross_game_rejected,
        "cross_date_rejected": cross_date_rejected,
        # The per-shape funnel, carried in the payload as well as the log so the
        # shortlist artifact holds it and a reader does not have to have been
        # watching the logs at the time.
        "venue_key_shape": {k: dict(v) for k, v in sorted(venue_key_shape.items())},
        "doubleheader_sides": dict(grid_dh_counts),
        # Reported for the same reason, and the DENOMINATOR beside it:
        # "no live venue edges" and "the comparison never ran" are different
        # facts that look identical without `sides_seen`.
        "ambiguous_unnamed_rejected": ambiguous_unnamed_rejected,
        "venue_basis_rows": venue_basis_rows,
        # `#764`. Count, switch and named contracts, returned as well as printed.
        "unnamed_role_key_detected": unnamed_role_key_detected,
        "unnamed_role_key_refusal_enabled": _UNNAMED_ROLE_KEY_REFUSAL_ENABLED,
        "unnamed_role_key_sample": list(unnamed_role_key_sample),
        # `#S6a`. Returned as well as printed so a caller can aggregate the
        # coverage across sports without parsing logs.
        "fee_multiplier_resolved": fee_multiplier_resolved,
        "fee_multiplier_unresolved": fee_multiplier_unresolved,
        "fee_unresolved_series": dict(sorted(fee_unresolved_series.items())),
        # The raw ages, so a caller can aggregate across sports.
        "live_venue_ages": live_venue_ages,
        "by_source": by_source,
        "benchmark_rows": benchmark_rows,
        "benchmark_skipped": benchmark_skipped,
        "source_status": (payload or {}).get("by_source"),
    }


# The states in which a PREGAME book price stops being a description of the
# market. Same vocabulary `opportunity_gate` and `live_gameline_join` use.
_LIVE_STATES = frozenset({"live", "in_progress"})

# How far behind the live venue a book may lag and still count as a peer in the
# fair-value median. `opportunity_gate.LIVE_MARKET_MAX_AGE_SECONDS` is the same
# 900s ceiling the gate applies to a live row's own price -- read from there so
# the staleness the board ENFORCES and the staleness it BENCHMARKS AGAINST
# cannot drift apart.
try:  # pragma: no cover - import-order guard, not a behaviour branch
    from syndicate.features.shared.opportunity_gate import (
        LIVE_MARKET_MAX_AGE_SECONDS as _BENCHMARK_SUPERSEDE_LAG_SECONDS,
    )
except ImportError:  # pragma: no cover
    _BENCHMARK_SUPERSEDE_LAG_SECONDS = 900.0


# `venue_basis_edge`'s vocabulary for the venue, which is NOT this module's.
# Quotes carry `polymarket_us`; the fee model and `IN_PLAY_VENUES` know
# `polymarket`. Mapped explicitly rather than string-trimmed, so a new source
# name has to be considered rather than silently falling through to a refusal
# that reads like "no edge found".
_VENUE_BASIS_NAME = {"polymarket_us": "polymarket", "kalshi": "kalshi"}

# Imported defensively for the same reason `opportunity_gate` is below: this
# module is imported during board build, and a hard failure here would take out
# the price reprice -- which works and is measured -- for the sake of a
# display-only annotation that does not. None means the annotation is skipped
# and every other behaviour in this file is unchanged.
try:  # pragma: no cover - import-order guard, not a behaviour branch
    from syndicate.features.shared.venue_basis_edge import (
        venue_basis_edge as _venue_basis_edge,
    )
except ImportError:  # pragma: no cover
    _venue_basis_edge = None

# THE FEE TABLE LIVES IN ONE PLACE. `#S6a`. Imported rather than re-typed:
# two copies of a fee schedule diverge, and the wrong one gets believed. Same
# defensive shape as above -- None means every Kalshi row falls back to the
# full rate exactly as it did before this change, which is the conservative
# direction and never the expensive one.
try:  # pragma: no cover - import-order guard, not a behaviour branch
    from syndicate.features.shared.venue_fees import (
        kalshi_fee_multiplier_for_series as _kalshi_fee_multiplier_for_series,
    )
except ImportError:  # pragma: no cover
    _kalshi_fee_multiplier_for_series = None


def _resolved_kalshi_fee_multiplier(quote: Any) -> float | None:
    """The declared multiplier for THIS quote's series, or None for unknown.

    None is the signal `venue_basis_edge` already understands: assume the FULL
    rate and stamp `fee_is_upper_bound`. Everything that is not a Kalshi quote
    with a readable, MAPPED series ticker lands there.

    **THE ASYMMETRY IS DELIBERATE AND IT IS NOT A WASH.** Overstating a fee
    can only shrink an edge -- the cost is an opportunity that goes unshown,
    and nobody loses money on a bet not placed. Understating one invents edge
    that is not there and loses money on every fill. So an unmapped or
    unreadable series keeps today's behaviour EXACTLY, and nothing here ever
    guesses a cheaper rate from a prefix, a sport, or a market family
    (`venue_fees` names three such rules its own table falsifies).
    """
    if _kalshi_fee_multiplier_for_series is None:
        return None
    if str(getattr(quote, "source", None) or "") != "kalshi":
        # Polymarket's fee is flat and measured; it has no multiplier and must
        # not be handed one. `venue_basis_edge` ignores the argument on that
        # branch, but passing a Kalshi number on a Polymarket row would be a
        # lie in the payload even where it is inert.
        return None
    return _kalshi_fee_multiplier_for_series(getattr(quote, "venue_ref", None))


def _reprice_live_benchmark(
    row: Mapping[str, Any],
    side_names: list[str],
    venue_quotes: Mapping[str, Any],
    *,
    now: float | None,
) -> str:
    """Move a LIVE row's fair-value benchmark onto the venue that priced it.

    --------------------------------------------------------------------------
    THE DEFECT THIS FIXES: ONE ROW, TWO VINTAGES
    --------------------------------------------------------------------------

    Re-pricing `best` alone put a LIVE price on the row and left every
    fair-value benchmark pregame. The board then compared them:

      * `layer2_board._fair_by_side` de-vigs `row["cells"]` -- the per-book
        prices, all OddsAPI, captured before first pitch.
      * `prop_projections._no_vig_over_probability` de-vigs `row["consensus"]`,
        the same pregame capture, and that is `market_fair_prob_over`.
      * `live_gameline_join.price_moneyline` subtracts that pregame fair from
        the LIVE re-sim's win probability.

    A team three runs up in the 7th is ~0.90 to the live model and ~0.55 to the
    pregame consensus. The subtraction reports a 35-point edge that is entirely
    the gap between two clocks, and `layer2_board._MODEL_EDGE_MAX_POINTS` then
    drops it -- correctly, since a 35-point edge is exactly the units/vintage
    mismatch that bound exists to catch (`todo.md`: "should be permanent").

    So the observed `refusals={'no_model_edge_pct': 14}` is the guard working.
    **The bound is not the bug and is not touched here.** The bug is that the
    only number on the row that knew the game had started was the price.

    --------------------------------------------------------------------------
    FOUR CONDITIONS, EACH LOAD-BEARING
    --------------------------------------------------------------------------

    1. **LIVE ROWS ONLY.** On a pregame game the multi-book consensus is a real
       consensus of the current market and is left completely alone -- replacing
       five books with one venue there would throw away the median that stops a
       single fat-fingered book moving the benchmark (`#384`).

    2. **EVERY SIDE, OR NO SIDE.** A de-vig mixing a live venue price for home
       with a pregame consensus for away spans two vintages and is worse than
       the stale pair it replaces. All sides come from the same venue or nothing
       is written.

    3. **ONE VENUE PER ROW.** Both sides must come from the SAME source, for the
       reason `_fair_by_side` already documents at length: the best over at one
       book and the best under at another sum to less than a market, and
       normalising that to 1.0 launders a line-shopping edge into the fair
       price.

    4. **STRICTLY FRESHER.** Same rule as the price reprice above -- this can
       never age a benchmark up.

    Writes `cells` AND `consensus` because they feed two different readers:
    `_fair_by_side` reads `cells` (and needs the venue present as a book quoting
    every leg, which is exactly what condition 2 guarantees), while
    `market_fair_prob_over` reads `consensus`. Updating one and not the other is
    how the board's EV and the live edge would come to disagree.

    Returns "repriced", or the name of the condition that refused, so a zero is
    attributable rather than bare.
    """
    if not isinstance(row, dict):
        return "row_not_mutable"
    if len(side_names) < 2:
        return "not_two_sided"
    game = row.get("game")
    state = str((game or {}).get("state") or "").strip().lower() if isinstance(game, Mapping) else ""
    if state not in _LIVE_STATES:
        return "not_live"
    if len(venue_quotes) != len(side_names):
        return "venue_did_not_price_every_side"
    sources = {quote.source for quote in venue_quotes.values()}
    if len(sources) != 1:
        return "sides_from_different_venues"

    source = next(iter(sources))
    book = _VENUE_BOOK_NAME.get(source, source)
    ages = [quote.age_seconds(now=now) for quote in venue_quotes.values()]
    venue_age = max(ages) if ages else None
    if venue_age is None:
        return "venue_quote_has_no_age"
    existing_age = _as_float_or_none(row.get("age_seconds"))
    if existing_age is not None and existing_age <= venue_age:
        return "existing_benchmark_is_fresher"

    cells = row.get("cells")
    if not isinstance(cells, dict):
        cells = {}
        row["cells"] = cells
    venue_cells = cells.get(book)
    if not isinstance(venue_cells, dict):
        venue_cells = {}
        cells[book] = venue_cells

    consensus = row.get("consensus")
    if not isinstance(consensus, dict):
        consensus = {}
        row["consensus"] = consensus

    for side_key in side_names:
        quote = venue_quotes[side_key]
        price = int(quote.american)
        age = quote.age_seconds(now=now)
        venue_cells[side_key] = {
            "price": price,
            "bookmaker": book,
            "age_seconds": age,
            "seen_age_seconds": age,
            # Never stale by construction -- it just cleared the strictly-fresher
            # check above -- and `book_grid`'s consensus builder drops stale
            # cells, so an unset flag here would read as unknown.
            "stale": False,
            "price_source": source,
        }
        # A plain american price, which is the shape `book_grid` writes and
        # `_no_vig_over_probability` reads via `_implied`.
        consensus[side_key] = price

    # SET THE SUPERSEDED BOOKS ASIDE, or the median puts them back.
    #
    # `_fair_by_side` de-vigs EVERY book in `cells` and takes the MEDIAN across
    # them (`#384`, so one fat-fingered book cannot move the benchmark). With
    # the venue merely ADDED, a live -900 and a pregame -120 de-vig to ~0.90 and
    # ~0.50 and the median of the two is ~0.70 -- half the vintage gap, which is
    # the same defect at half the size. Caught by
    # `test_the_devig_the_board_will_run_is_now_live_on_both_legs`, which asserted
    # ~0.90 and read 0.6999.
    #
    # A book that is itself quoting the live market STAYS a peer -- the rule is
    # about vintage, not about preferring the venue. Only books lagging the
    # venue by more than the live-market ceiling move.
    #
    # MOVED, NOT DELETED. `cells_superseded` keeps the pregame observation on
    # the row: it is a real record of an earlier market and the ledger reads it.
    superseded = row.get("cells_superseded")
    if not isinstance(superseded, dict):
        superseded = {}
    for other in [key for key in cells if key != book]:
        other_cells = cells.get(other)
        if not isinstance(other_cells, Mapping):
            continue
        other_ages = [
            _as_float_or_none(cell.get("age_seconds"))
            for cell in other_cells.values()
            if isinstance(cell, Mapping)
        ]
        present = [age for age in other_ages if age is not None]
        # An age nobody stamped is unknown, not fresh: a book with no clock
        # cannot be shown to be quoting the live market, and this is the
        # direction that fails safe.
        if present and len(present) == len(other_ages):
            if min(present) - venue_age <= _BENCHMARK_SUPERSEDE_LAG_SECONDS:
                continue
        superseded[other] = cells.pop(other)
    if superseded:
        row["cells_superseded"] = superseded

    books = row.get("books")
    if isinstance(books, list):
        row["books"] = [name for name in books if name not in superseded]
        if book not in row["books"]:
            row["books"].append(book)
        row["books_quoting"] = len(row["books"])
    return "repriced"
