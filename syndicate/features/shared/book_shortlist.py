"""THE ONE OWNER of "which books can this operator actually bet".

WHY THIS FILE EXISTS. The list lived as a client-side JS array inside a Jinja
template (`templates/shared/layer1_board.html:267`, `DEFAULT_BOOKS`), which made
it Layer 1's private preference. Layer 2 had no equivalent and no allowlist of
any kind, so it shopped 36 books and recommended prices at books the user cannot
place a bet at.

Measured on the served Layer 2 shortlist 2026-08-16T16:20:21Z, 108 rows:

    best book OUTSIDE Layer 1's list    27 of 108   25.0%
      betopenly      16
      betfair_ex_eu   9
      betsson         2

Copying the array into Layer 2 would have produced a second owner that can
drift, which is the shape this repo has paid for before (`#245`'s dead-market
rule written twice, `board_cross_book`'s pairing guard duplicated). So: ONE
list, in Python, read by both surfaces. Layer 1 renders its "My books / All
books" toggle from it; Layer 2 restricts best-price selection to it.

**A FILTER ON SELECTION, NEVER ON FETCH.** Every book still arrives in the
payload and every price is still recorded in `book_prices` for the CLV join --
which needs the widest possible book overlap, and is the reason
`book_prices` keeps all 36. This bounds only WHICH PRICE WE RECOMMEND. A price
that exists is never invisible; it is one "All books" click away on Layer 1.

ORDER IS MEANINGFUL AND IS NOT ALPHABETICAL. Majors first, then the sharp and
exchange prices, then the prediction markets -- the order they are actually read
in. Alphabetical put `betanysports` ahead of `draftkings`. Carried over verbatim
from the Layer 1 array so that moving the owner changes no rendering.
"""

from __future__ import annotations

from collections.abc import Mapping

from typing import Any, Iterable, Mapping

# Verbatim from `layer1_board.html`'s DEFAULT_BOOKS, order preserved.
DEFAULT_BOOKS: tuple[str, ...] = (
    "draftkings",
    "fanduel",
    "betmgm",
    "williamhill_us",
    "betrivers",
    "fanatics",
    # Added 2026-10-02 (lane `layer2-freshness-1h`, user: "Yes, add both" -- the
    # user bets at both). On the fleet that day they were the ONLY books quoting
    # most NCAAF player props both ways: 1,442 of 2,756 priced NCAAF prop sides
    # had no other book, so `no_bettable_book` dropped them and the board served
    # 0 NCAAF props while paying ~250 OddsAPI credits a run to capture them.
    "betonlineag",
    "bovada",
    "pinnacle",
    "novig",
    "prophetx",
    "kalshi",
    "polymarket",
)



def _books_from_config() -> "dict | None":
    """Row 13b: `config/books.json` replaces the two constants only when
    SYNDICATE_CONFIG_BOOKS=on (absent = off = the lists in this file, byte-identical).
    Read once at import, so a config edit takes effect at the next process start."""
    from syndicate.features.shared import config_registry

    if not config_registry.config_enabled("books"):
        return None
    return config_registry.load("books")


_BOOKS_CONFIG = _books_from_config()
if _BOOKS_CONFIG is not None:
    DEFAULT_BOOKS = tuple(str(b) for b in _BOOKS_CONFIG["default_books"])

_DEFAULT_BOOK_SET = frozenset(DEFAULT_BOOKS)

# BOOKS WE READ DIRECTLY FROM THE VENUE, so the AGGREGATOR'S copy of them must
# not also enter the grid.
#
# `[USER DECISION 2026-08-25]`: turn off the OddsAPI feed for these two, keeping
# `novig` and `prophetx` -- which have no direct feed at all (novig is
# `switched_off`) and whose paper books would otherwise stop pricing entirely.
#
# THE CONFLICT THIS ENDS: one venue quoting two different numbers under one
# name. `venue_quote_fanin.apply_venue_quotes_to_grid` writes the DIRECT price
# with `bookmaker="kalshi"`/`"polymarket"`, and the OddsAPI shard writes its own
# view of the same venue under the same names. Both then sit in `cells`, which
# `layer2_board._fair_by_side` de-vigs and `book_prices` is built from -- so the
# fair value could be computed against a price the venue is not showing, and
# `best_bettable` could name a price we would never be filled at.
#
# **THIS IS A FETCH-SIDE RULE AND THE MODULE HEADER SAYS THERE ARE NONE.** That
# rule -- "a filter on selection, never on fetch" -- exists so a price that is
# real is never invisible. This does not violate its purpose: the price is not
# being hidden, it is being DEDUPLICATED against a better observation of the
# same venue. The name lives here because this file is the one owner of book
# identity; the exclusion is applied in `book_grid`, at the single point where
# shard rows become grid cells.
#
# **THE COST, STATED:** `book_prices` is built from `cells`, so the aggregator's
# kalshi/polymarket closing prices leave the CLV join too. `order_clv`'s headline
# is same-book CLV, and for those two venues the direct feed is now the only
# source of both entry and close -- which is what same-book means. Whether the
# aggregator was supplying them at all is MEASURED rather than assumed: see the
# drop counter at the call site.
DIRECT_FEED_BOOKS: frozenset[str] = frozenset({"kalshi", "polymarket"})
if _BOOKS_CONFIG is not None:
    DIRECT_FEED_BOOKS = frozenset(str(b) for b in _BOOKS_CONFIG["direct_feed_books"])


#: The field a quote row carries to say WHO observed it, and the value that means
#: "straight from the venue". Stamped via `append_book_quotes(extra=...)`, which
#: already exists for constant per-row fields.
QUOTE_SOURCE_FIELD = "source"
QUOTE_SOURCE_VENUE_DIRECT = "venue_direct"


def is_venue_direct_row(row: Any) -> bool:
    """Was this row observed at the venue rather than through the aggregator?

    **ABSENT MEANS NO, and that is the conservative branch here** -- an untagged
    row keeps today's behaviour exactly (a direct-feed book gets dropped from the
    grid). The permissive direction would admit an aggregator's copy of a venue
    under the venue's own name, which is the double-count
    `is_direct_feed_book`'s caller exists to prevent.
    """
    if not isinstance(row, Mapping):
        return False
    return str(row.get(QUOTE_SOURCE_FIELD) or "").strip().lower() == QUOTE_SOURCE_VENUE_DIRECT


def drop_from_grid(row: Any) -> bool:
    """Should this quote row be refused before it becomes a grid cell?

    THE RULE IS "ONE PRICE SOURCE PER VENUE", NOT "NO EXCHANGES"
    -----------------------------------------------------------
    `[USER DECISION 2026-08-25]` dropped kalshi/polymarket rows by NAME, because
    the direct venue feed wrote those venues into `best` separately and an
    OddsAPI row under the same name would put a second, different number for the
    same venue into the same de-vig.

    That premise held while the shard carried only the aggregator's copy.
    Measured 2026-09-01, it no longer does: a second lane began writing Kalshi's
    OWN prices into `book_quotes`, and a row carries no provenance -- schema is
    `away_team, book_updated_at, bookmaker, captured_at, commence_time, date,
    event_id, home_team, kind, line, market, player_name, price, segment,
    selection, snapshot_ts, sport`, where `kind` is game/prop. So the name-only
    rule discards the DIRECT price too, and Layer 1 and the book-grid see no
    exchange at all: `apply_venue_quotes_to_grid`, which supplies them the other
    way, has exactly one caller (`pipeline/layer2_shortlist.py`).

    So the refusal now asks the question the rule was always about -- is this the
    aggregator's copy of a venue we read directly? -- instead of the proxy it
    used when only one answer was possible.
    """
    if not is_direct_feed_book((row or {}).get("bookmaker") if isinstance(row, Mapping) else None):
        return False
    return not is_venue_direct_row(row)


def is_direct_feed_book(book: Any) -> bool:
    """Do we read this book straight from the venue rather than the aggregator?

    Blank/unknown is False -- the permissive direction here KEEPS a row, which
    matches `freshest_rows_for_grid`'s own rule that rows with an empty book are
    kept because one can still anchor a line.
    """
    if book is None:
        return False
    return str(book).strip().lower() in DIRECT_FEED_BOOKS


def is_bettable(book: Any) -> bool:
    """Is this a book the operator holds an account with?

    Unknown/blank is NOT bettable. `learnings.md`'s standing rule --
    "unknown must not default permissive" -- applies directly: an absent
    bookmaker resolving to the permissive branch would readmit exactly the rows
    this filter exists to remove, and would do it silently.
    """
    if book is None:
        return False
    return str(book).strip().lower() in _DEFAULT_BOOK_SET


def bettable_prices(book_prices: Mapping[str, Any] | None) -> dict[str, int]:
    """The subset of a `{book: price}` map the operator can actually bet."""
    out: dict[str, int] = {}
    for book, price in (book_prices or {}).items():
        if not is_bettable(book):
            continue
        try:
            out[str(book).strip().lower()] = int(price)
        except (TypeError, ValueError):
            continue
    return out


def best_bettable(
    book_prices: Mapping[str, Any] | None,
    *,
    effective_prob: Any = None,
    runner_up: dict | None = None,
) -> tuple[str, int] | None:
    """Best price among books we can bet, or None when none of them quote it.

    None is a REAL and load-bearing answer, not an error. 9 of the 27 offending
    rows in the measurement above were `h2h_lay` quoted only by `betfair_ex_eu`
    and `matchbook` -- exchange lay markets. Those do not degrade to a worse
    price under this list; they have no price at all, and the caller must drop
    the row rather than fall back to an unbettable book.

    Ties keep the FIRST book in `DEFAULT_BOOKS` order rather than an arbitrary
    dict-iteration winner, so the same input always names the same book -- a
    recommendation that changes book between two identical builds is
    indistinguishable from a real line move to anyone reading the artifact.
    """
    priced = bettable_prices(book_prices)
    if not priced:
        return None
    if effective_prob is not None:
        # CHOOSE BY COST AFTER FEES (default off). `effective_prob(book, price)` is the implied probability plus the
        # venue's fee per contract, so an exchange whose raw price is best but whose fee takes more than the gap
        # loses to a slightly worse sportsbook price. Lower is better; ties keep DEFAULT_BOOKS order. The
        # runner-up is written to `runner_up` so the effect of the choice can be measured.
        scored: list[tuple[float, int, str, int]] = []
        for order, book in enumerate(DEFAULT_BOOKS):
            price = priced.get(book)
            if price is None:
                continue
            try:
                cost = float(effective_prob(book, price))
            except Exception:  # noqa: BLE001 -- an unreadable fee falls back to the raw price below
                scored = []
                break
            scored.append((cost, order, book, price))
        if scored:
            scored.sort()
            if runner_up is not None and len(scored) > 1:
                runner_up.update({"bookmaker": scored[1][2], "price": scored[1][3]})
            return scored[0][2], scored[0][3]
    best_book: str | None = None
    best_price: int | None = None
    for book in DEFAULT_BOOKS:  # iterate the ORDER, so ties are deterministic
        price = priced.get(book)
        if price is None:
            continue
        # `_better`'s comparison, restated here rather than imported: raw
        # American ints order correctly in both signs (larger positive pays
        # more; negative closer to zero pays more), so one `>` is the whole
        # rule and importing `book_grid` for it would couple this module to the
        # grid builder it is meant to be independent of.
        if best_price is None or price > best_price:
            best_book, best_price = book, price
    if best_book is None or best_price is None:
        return None
    return best_book, best_price


def books_seen(rows: Iterable[Mapping[str, Any]]) -> set[str]:
    """Every book quoted anywhere in a row set -- the "All books" denominator."""
    seen: set[str] = set()
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        quote = row.get("quote")
        prices = quote.get("book_prices") if isinstance(quote, Mapping) else None
        for book in (prices or {}):
            token = str(book).strip().lower()
            if token:
                seen.add(token)
    return seen
