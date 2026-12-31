"""One rule for WHICH book's line a page shows (the "one brain" audit, display only; nothing here places, sizes or gates a bet).

AMYN 2026-12-31: "if you don't have a Fanatics line to show then go to DK, then the best available, instead of saying you have no line" (said about Ask's 1H
basketball lines). The coordinator made it the app-wide order:

    1. Fanatics, if it has a FRESH quote for this exact market and segment;
    2. else DraftKings, if fresh;
    3. else the best available FRESH quote from any other sportsbook (the line most books agree on, then the best price on it), ALWAYS naming the book;
    4. "no line" only when no sportsbook has one, and then with the reason (nothing quoted vs only stale quotes).

A segment is part of the question: a Fanatics FULL-GAME quote never stands in for a 1H, 1Q or period line. Exchanges (Kalshi, Polymarket and the other direct-feed
books in `config/books.json`) are probabilities, not sportsbook lines, and are not offered here.
Freshness is "last checked" age, judged against `max_age_s` that the CALLER takes from the registry (one named limit per use); this module holds no limit.
Pure: it reads the quotes it is given (from the slate board file / the book grid) and does no fetching.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

LEAD_BOOKS = ("fanatics", "draftkings")
EXCHANGE_BOOKS = frozenset({"kalshi", "polymarket", "novig", "prophetx"})
# Fallback order for ties among the "other" books (mirrors `config/books.json` default_books, minus the lead books and exchanges).
OTHER_BOOK_ORDER = ("fanduel", "betmgm", "williamhill_us", "betrivers", "betonlineag", "bovada", "pinnacle", "espnbet", "hardrockbet")
_ALIASES = {"fanatics sportsbook": "fanatics", "fanatics_sportsbook": "fanatics", "dk": "draftkings", "draft kings": "draftkings",
            "fd": "fanduel", "fan duel": "fanduel", "mgm": "betmgm", "bet mgm": "betmgm", "caesars": "williamhill_us", "williamhill": "williamhill_us",
            "espn bet": "espnbet", "hard rock": "hardrockbet", "hardrock": "hardrockbet"}
_SEGMENT_ALIASES = {"": "full", "game": "full", "full_game": "full", "fg": "full", "1h": "h1", "first_half": "h1", "h1": "h1", "2h": "h2", "second_half": "h2",
                    "h2": "h2", "1q": "q1", "q1": "q1", "2q": "q2", "q2": "q2", "3q": "q3", "q3": "q3", "4q": "q4", "q4": "q4", "p1": "p1", "p2": "p2", "p3": "p3"}


def book_key(value: Any) -> str:
    text = str(value or "").strip().lower().replace("-", "_")
    return _ALIASES.get(text, text.replace(" ", "_"))


def segment_key(value: Any) -> str:
    text = str(value or "").strip().lower().replace(" ", "_")
    return _SEGMENT_ALIASES.get(text, text)


def _num(value: Any) -> float | None:
    try:
        return None if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return None


def _price_cost(price: Any) -> float:
    """Lower is a better price for the bettor: the price's implied probability, from the one owner (`opportunity_signals.implied_probability`), not a
    new american-to-decimal copy. A missing or unreadable price sorts last."""
    from syndicate.features.shared.opportunity_signals import implied_probability

    value = implied_probability(price)
    return 1.0 if value is None else float(value)


def select_quotes(rows: Iterable[Mapping[str, Any]], *, market: str, segment: str = "full", side: str | None = None) -> list[Mapping[str, Any]]:
    """The quotes for ONE market, ONE segment (and side when given). A quote with no `segment` is a full-game quote."""
    want_seg, want_market = segment_key(segment), str(market or "").strip().lower()
    out = []
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("market") or "").strip().lower() != want_market:
            continue
        if segment_key(row.get("segment")) != want_seg:
            continue
        if side is not None and str(row.get("side") or "").strip().lower() != str(side).strip().lower():
            continue
        out.append(row)
    return out


def _fresh(row: Mapping[str, Any], max_age_s: float) -> bool:
    age = _num(row.get("age_s") if row.get("age_s") is not None else row.get("last_checked_age_s"))
    return age is not None and age <= float(max_age_s)


def _answer(row: Mapping[str, Any], source: str, note: str | None) -> dict[str, Any]:
    return {"book": book_key(row.get("book")), "line": _num(row.get("line")), "price": _num(row.get("price")),
            "age_s": _num(row.get("age_s") if row.get("age_s") is not None else row.get("last_checked_age_s")), "source": source, "note": note, "why_not": None}


def pick_line(quotes: Iterable[Mapping[str, Any]], *, max_age_s: float) -> dict[str, Any]:
    """The line to show from quotes already narrowed with `select_quotes`. Returns {book, line, price, age_s, source, note, why_not}.

    `source` is "fanatics", "draftkings", "best_other" or None. `note` says why the lead book was skipped. `why_not` is set only when no line is returned.
    """
    rows = [r for r in (quotes or []) if isinstance(r, Mapping) and book_key(r.get("book")) not in EXCHANGE_BOOKS and book_key(r.get("book"))]
    empty = {"book": None, "line": None, "price": None, "age_s": None, "source": None, "note": None}
    if not rows:
        return {**empty, "why_not": "no sportsbook has quoted this line"}
    by_book: dict[str, Mapping[str, Any]] = {}
    for r in rows:                                       # one quote per book: the freshest
        k = book_key(r.get("book"))
        age = _num(r.get("age_s") if r.get("age_s") is not None else r.get("last_checked_age_s"))
        cur = by_book.get(k)
        cur_age = _num(cur.get("age_s") if cur is not None and cur.get("age_s") is not None else (cur or {}).get("last_checked_age_s")) if cur is not None else None
        if cur is None or (age is not None and (cur_age is None or age < cur_age)):
            by_book[k] = r
    skipped: list[str] = []
    for lead in LEAD_BOOKS:
        row = by_book.get(lead)
        if row is None:
            skipped.append(f"{lead}: no quote")
        elif not _fresh(row, max_age_s):
            skipped.append(f"{lead}: last checked over {int(max_age_s)} s ago")
        elif _num(row.get("price")) is None and _num(row.get("line")) is None:
            skipped.append(f"{lead}: empty quote")
        else:
            return _answer(row, lead, "; ".join(skipped) or None)
    others = [r for k, r in by_book.items() if k not in LEAD_BOOKS and _fresh(r, max_age_s) and (_num(r.get("price")) is not None or _num(r.get("line")) is not None)]
    if others:
        counts: dict[float | None, int] = {}
        for r in others:
            counts[_num(r.get("line"))] = counts.get(_num(r.get("line")), 0) + 1
        top = max(counts.values())
        main_lines = [ln for ln, c in counts.items() if c == top]
        main = sorted(main_lines, key=lambda ln: (ln is None, abs(ln) if ln is not None else 0.0))[0]   # tie: the line nearest a pick'em
        pool = [r for r in others if _num(r.get("line")) == main]
        order = {b: i for i, b in enumerate(OTHER_BOOK_ORDER)}
        pool.sort(key=lambda r: (_price_cost(r.get("price")), order.get(book_key(r.get("book")), 99)))
        return _answer(pool[0], "best_other", "; ".join(skipped) or None)
    return {**empty, "why_not": "every sportsbook's quote was last checked over the limit" if by_book else "no sportsbook has quoted this line",
            "note": "; ".join(skipped) or None}
