"""`SYNDICATE_CLV_SAME_BOOK_INDEX`: the same-book alternate scan, indexed (todo #872).

The scan in `compute_clv_for_date` walks every odds-history key per started,
history-missed game-line opening (O(openings x markets)); the index must give
the SAME report: same candidates, same `markets` order, same first-match break,
same key parsing (no `event_id=` prefix filter). Absent = off = the shipped scan.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import clv_join
from syndicate.features.shared.clv_join import compute_clv_for_date

_OPEN_AT = datetime(2026, 8, 14, 18, 0, tzinfo=timezone.utc)
_EVENT = "2124d4bb5569819a30020e5b907ca202"
_TEAMS = "home_team=Cincinnati Reds|away_team=Miami Marlins"


def _opening(event_id=_EVENT, market="h2h", segment=None, book_prices=None, bookmaker="polymarket", side="home"):
    row = {
        "sport": "mlb",
        "event_id": event_id,
        "home_team": "Cincinnati Reds",
        "away_team": "Miami Marlins",
        "market": market,
        "side": side,
        "bookmaker": bookmaker,
        "price": -120,
        "commence_time": "2026-08-14T23:00:00Z",
        "player_name": None,
        "quote": {"price": -120, "bookmaker": bookmaker,
                  "book_prices": book_prices if book_prices is not None else {bookmaker: -120}},
        "line": None,
    }
    if segment is not None:
        row["segment"] = segment
    return row


def _state(captured_at="2026-08-14T22:30:00+00:00", home="-150", away="+118"):
    point = {"captured_at": captured_at, "entity": "Cincinnati Reds",
             "last_odds": float(home), "line": {"home_odds": home, "away_odds": away}}
    return {"history": [point], "closing_price": None, "closing_line": None}


class _CountingMarkets(dict):
    """A dict that counts `.items()` walks: the scan walks once per opening."""

    walks = 0

    def items(self):  # noqa: D401
        type(self).walks += 1
        return super().items()


def _markets():
    # Order matters: the first qualifying book in `markets` order must win.
    return {
        # A non-Mapping state at a book we priced: skipped by both modes.
        f"event_id={_EVENT}|{_TEAMS}|market=h2h|bookmaker=betmgm": None,
        # A later-than-kickoff observation at a priced book: qualifies on book but
        # resolves no close, so the walk must go on past it.
        f"event_id={_EVENT}|{_TEAMS}|market=h2h|bookmaker=caesars": _state("2026-08-14T23:30:00+00:00"),
        # NOT starting `event_id=`: the scan still matches it, so the index must.
        f"{_TEAMS}|event_id={_EVENT}|market=h2h|bookmaker=DraftKings ": _state(home="-140", away="+112"),
        # Same event + market, another SEGMENT: never a candidate.
        f"event_id={_EVENT}|{_TEAMS}|market=h2h|segment=h1|bookmaker=fanduel": _state(home="-110", away="-110"),
        # A second qualifying book, later in order: must lose to draftkings.
        f"event_id={_EVENT}|{_TEAMS}|market=h2h|bookmaker=fanduel": _state(home="-160", away="+125"),
        # Its own segment's book: qualifies for the h1 opening only.
        f"event_id={_EVENT}|{_TEAMS}|market=totals|bookmaker=fanduel": _state(),
        # Another event entirely.
        f"event_id=other|{_TEAMS}|market=h2h|bookmaker=fanduel": _state(),
    }


def _record(tmp_path):
    from syndicate.features.shared.clv_opening_ledger import record_openings

    all_books = {"polymarket": -120, "betmgm": -125, "caesars": -130, "draftkings": -132, "fanduel": -135}
    record_openings(
        [
            _opening(book_prices=all_books),
            _opening(segment="h1", book_prices=all_books),
            _opening(side="away", book_prices={"polymarket": 110, "fanduel": 118}),
            _opening(event_id="nomatch", book_prices=all_books),
            _opening(market="spreads", book_prices={"polymarket": -110}),
        ],
        date="2026-08-14", now=_OPEN_AT, root=tmp_path,
    )


def _run(tmp_path, monkeypatch, value, markets=None):
    if value is None:
        monkeypatch.delenv(clv_join.SAME_BOOK_INDEX_ENV, raising=False)
    else:
        monkeypatch.setenv(clv_join.SAME_BOOK_INDEX_ENV, value)
    return compute_clv_for_date(
        "2026-08-14", "mlb", root=tmp_path,
        history_payload={"markets": markets if markets is not None else _markets()},
    )


@pytest.mark.parametrize("raw,expected", [
    (None, False), ("", False), ("0", False), ("off", False), ("no", False),
    ("1", True), ("true", True), ("YES", True), (" on ", True),
])
def test_absent_is_off_and_only_truthy_values_switch_it_on(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv(clv_join.SAME_BOOK_INDEX_ENV, raising=False)
    else:
        monkeypatch.setenv(clv_join.SAME_BOOK_INDEX_ENV, raw)
    assert clv_join.same_book_index_enabled() is expected


def test_off_and_on_take_different_paths(tmp_path, monkeypatch, capsys):
    """Reachability first: off walks every key per entering opening, on never does."""
    _record(tmp_path)

    _CountingMarkets.walks = 0
    _run(tmp_path, monkeypatch, None, markets=_CountingMarkets(_markets()))
    off_walks = _CountingMarkets.walks
    off_log = capsys.readouterr().out

    built = []
    real = clv_join._same_book_alternate_index
    monkeypatch.setattr(clv_join, "_same_book_alternate_index",
                        lambda markets: built.append(1) or real(markets))
    _CountingMarkets.walks = 0
    _run(tmp_path, monkeypatch, "1", markets=_CountingMarkets(_markets()))
    on_walks = _CountingMarkets.walks
    on_log = capsys.readouterr().out

    # 4 openings enter the scan (the spreads opening has one book_price, polymarket,
    # and no key, so it enters too: 5). Off: 1 walk for by_event_market + 1 per entry.
    assert "CLV_SAME_BOOK date=2026-08-14 sport=mlb mode=off entries=5 markets=7" in off_log
    assert "CLV_SAME_BOOK date=2026-08-14 sport=mlb mode=on entries=5 markets=7" in on_log
    assert off_walks == 1 + 5
    assert on_walks == 1 + 1, "on builds the index once and never rescans"
    assert built == [1], "the index is built lazily, once per call"


def test_the_index_is_never_built_when_nothing_enters_the_scan(tmp_path, monkeypatch):
    from syndicate.features.shared.clv_opening_ledger import record_openings

    # Own key resolves: the scan is never entered.
    record_openings([_opening(bookmaker="fanduel", book_prices={"fanduel": -135})],
                    date="2026-08-14", now=_OPEN_AT, root=tmp_path)
    monkeypatch.setattr(clv_join, "_same_book_alternate_index",
                        lambda markets: pytest.fail("built with no entry"))
    report = _run(tmp_path, monkeypatch, "1")
    assert report["rows"][0]["close_book_scope"] == "same_book"


def test_the_report_is_identical_off_and_on(tmp_path, monkeypatch, capsys):
    _record(tmp_path)
    off = _run(tmp_path, monkeypatch, None)
    on = _run(tmp_path, monkeypatch, "1")
    capsys.readouterr()
    assert on == off

    assert len(off["rows"]) == 3, off["unresolved"]
    def _seg(row):
        return "h1" if "|segment=h1|" in str(row.get("key")) else ""

    by = {(r.get("side"), _seg(r)): r for r in off["rows"]}
    assert len(by) == 3
    # The first qualifying book in markets order (draftkings, from a key NOT
    # starting `event_id=`, after a non-Mapping state and a post-kickoff close)
    # wins over fanduel.
    full = by[("home", "")]
    assert full["close_book_scope"] == "same_book"
    assert full["matched_bookmaker"] == "draftkings"
    assert full["open_price"] == -132
    # The h1 opening takes only the h1 key, never a full-game one.
    assert by[("home", "h1")]["matched_bookmaker"] == "fanduel"
    # Fanduel-only book_prices: draftkings does not qualify; fanduel's FULL-GAME
    # key does, and the h1 key that sits earlier in order does not.
    away = by[("away", "")]
    assert away["matched_bookmaker"] == "fanduel"
    assert away["open_price"] == 118
    assert away["close_price"] == 125


def test_existing_same_book_cases_agree_in_both_modes(tmp_path, monkeypatch, capsys):
    """Every same-book test in test_clv_join, run once per mode, gives one report."""
    import tests.test_clv_join as base

    names = [
        "test_a_same_book_pair_is_preferred_and_uses_that_books_own_opening",
        "test_without_our_price_at_that_book_it_stays_a_biased_fallback",
        "test_a_same_book_close_is_still_preferred_when_it_exists",
        "test_the_fallback_never_crosses_events_or_markets",
        "test_a_different_books_close_is_used_but_labelled",
    ]
    for value in (None, "1"):
        for name in names:
            sub = tmp_path / f"{name}-{value}"
            sub.mkdir()
            if value is None:
                monkeypatch.delenv(clv_join.SAME_BOOK_INDEX_ENV, raising=False)
            else:
                monkeypatch.setenv(clv_join.SAME_BOOK_INDEX_ENV, value)
            getattr(base, name)(sub)
    capsys.readouterr()
