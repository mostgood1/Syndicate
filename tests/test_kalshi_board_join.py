"""Matching a Kalshi market to the board row for the same bet.

#505 is the cautionary case: the settlement join matched on an id that changed
whenever the price moved and reported 4,560 no_key_match of 8,276. So these
tests are weighted toward the ways a join produces a CONFIDENT WRONG MATCH
rather than an obvious failure.
"""

from __future__ import annotations

import contextlib

from syndicate.features.shared import kalshi_board_join as mod_join

import pytest

from syndicate.features.shared.kalshi_board_join import (
    REASON_NO_BOARD_ROW,
    REASON_COMBINATORIAL,
    REASON_UNMAPPED_SERIES,
    REASON_UNREADABLE_TITLE,
    join_kalshi_to_board,
    normalize_person,
)


# --- the half-point convention --------------------------------------------


def test_names_normalise_across_accents_and_punctuation():
    """Feeds disagree on accents and suffixes; a period must not decide whether
    a bet matches."""
    assert normalize_person("José Ramírez") == normalize_person("Jose Ramirez")
    assert normalize_person("Ronald Acuña Jr.") == normalize_person("Ronald Acuna Jr")


def _kalshi(title="Andrew Abbott: 7+ strikeouts?", series="KXMLBKS", **kw):
    market = {
        # THE GAME DATE LIVES HERE, and this fixture is shaped like the real
        # thing for that reason: `KXMLBKS-26AUG242140MINATH-MINZMATTHEWS52-8`,
        # measured in production 2026-08-23T23:51Z. Until 2026-08-24 these
        # tests passed a date via `close_time` and the join read it there --
        # which is why a suite this size stayed green while production matched
        # ZERO markets for hours.
        "ticker": "KXMLBKS-26AUG22ABBOTT-7",
        "series": series,
        "title": title,
        "yes_american": -120,
        "no_american": 105,
        "yes_probability": 0.545,
        "no_probability": 0.488,
    }
    market.update(kw)
    return market


def _row(side="Over", line=6.5, market="pitcher_strikeouts", player="Andrew Abbott", **kw):
    row = {
        "sport": "mlb",
        "event_id": "evt-1",
        "market": market,
        "player_name": player,
        "line": line,
        "side": side,
        "model_edge_pct": 2.0,
        "quote": {"bookmaker": "draftkings", "price": -110},
    }
    row.update(kw)
    return row


def test_a_matching_bet_pairs_over_with_YES():
    report = join_kalshi_to_board([_kalshi()], [_row(side="Over")])
    assert report["matched"] == 1
    match = report["matches"][0]
    assert match["kalshi_side"] == "yes"
    assert match["kalshi_american"] == -120
    assert match["line"] == 6.5


def test_under_pairs_with_NO_and_takes_NOs_own_price():
    """yes and no are separately quoted and do not sum to 1 — the gap is the
    spread. Deriving one from the other would invent edge."""
    report = join_kalshi_to_board([_kalshi()], [_row(side="Under")])
    match = report["matches"][0]
    assert match["kalshi_side"] == "no"
    assert match["kalshi_american"] == 105


def test_both_sides_of_one_market_match_independently():
    report = join_kalshi_to_board([_kalshi()], [_row(side="Over"), _row(side="Under")])
    assert report["matched"] == 2
    assert {m["kalshi_american"] for m in report["matches"]} == {-120, 105}


def test_a_line_that_does_not_correspond_does_not_match():
    """The half-point test again, through the join: 7+ must not pair with 7.5."""
    report = join_kalshi_to_board([_kalshi()], [_row(line=7.5)])
    assert report["matched"] == 0
    assert report["reasons"][REASON_NO_BOARD_ROW] == 1


def test_a_different_player_does_not_match():
    report = join_kalshi_to_board([_kalshi()], [_row(player="Shane Baz")])
    assert report["matched"] == 0


def test_a_different_market_family_does_not_match():
    """A strikeouts market must never pair with an outs row at the same number."""
    report = join_kalshi_to_board([_kalshi()], [_row(market="pitcher_outs")])
    assert report["matched"] == 0


def test_parlay_markets_are_refused_by_name():
    report = join_kalshi_to_board(
        [_kalshi(series="KXMVECROSSCATEGORY", title="yes Tampa Bay,yes Shane Baz: 2+")],
        [_row()],
    )
    assert report["reasons"][REASON_COMBINATORIAL] == 1


def test_an_unparseable_title_is_named_separately_from_a_missing_row():
    """'We could not read this market' and 'Kalshi has nothing we bet' are
    different facts and must not share a counter."""
    # A SEASON-FUTURES title, confirmed unreadable in production
    # (`KXEREDIVISIE`, 2026-08-28). The old example here was "Will over 8.5
    # goals be scored?" -- which `_SOCCER_TOTAL` now READS, so it stopped being
    # an unparseable title and this test was asserting against a fixed bug.
    report = join_kalshi_to_board(
        [_kalshi(title="Will Zwolle win the 2026-27 Eredivisie?")], [_row()]
    )
    assert report["reasons"][REASON_UNREADABLE_TITLE] == 1
    assert REASON_NO_BOARD_ROW not in report["reasons"]


def test_accented_names_still_join():
    report = join_kalshi_to_board(
        [_kalshi(title="José Ramírez: 3+ strikeouts?")],
        [_row(player="Jose Ramirez", line=2.5)],
    )
    assert report["matched"] == 1


def test_every_market_is_accounted_for():
    """matched + refusals == markets in, or the join is not a measurement."""
    markets = [_kalshi(), _kalshi(series="KXMVECROSSCATEGORY"), _kalshi(title="junk")]
    report = join_kalshi_to_board(markets, [_row()])
    assert report["matched"] + sum(report["reasons"].values()) == len(markets)


def test_the_price_resolver_is_keyed_as_tightly_as_the_join():
    """A resolver looser than the join would silently reintroduce exactly the
    mismatches the join refuses."""
    from syndicate.features.shared.kalshi_board_join import kalshi_price_resolver

    resolve = kalshi_price_resolver([{
        # `board_event_id` IS PART OF THE KEY. The join copies it off the board
        # row, and without it every row of one market/line/side on the slate
        # shares a bucket -- the defect that stamped a BAL@STL slug on a CIN@SF
        # position on Polymarket, which copied this module's shape.
        "board_event_id": "evt-1",
        # CANONICAL, because that is what the join emits (`verdict["market"]`).
        # `_row_key` canonicalises the ROW's market and `_match_key` takes the
        # match's verbatim -- see `_match_key`'s docstring. A fixture using the
        # board's raw spelling is testing a match shape the join never builds.
        "market": "strikeouts", "player_name": "Andrew Abbott",
        "line": 6.5, "board_side": "over", "kalshi_american": -120,
    }])
    assert resolve(_row(side="Over", line=6.5)) == -120
    # Every one of these is a different bet and must not resolve.
    assert resolve(_row(side="Under", line=6.5)) is None
    assert resolve(_row(side="Over", line=7.5)) is None
    assert resolve(_row(side="Over", line=6.5, player="Shane Baz")) is None
    assert resolve(_row(side="Over", line=6.5, market="pitcher_outs")) is None
    # AND THE DIMENSION THIS TEST'S NAME CLAIMED AND DID NOT COVER: a different
    # GAME. Everything else identical, which is exactly the collision the old
    # key could not see. Cross-game coverage for both venues lives in
    # `test_polymarket_resolver_wrong_game.py`.
    assert resolve(_row(side="Over", line=6.5, event_id="evt-2")) is None


# --- the join must stay inside one slate -----------------------------------


def test_a_market_for_another_date_is_refused():
    """MEASURED 2026-08-23T04:22Z: Kalshi was quoting tomorrow's MLB while the
    board had rolled to European soccer. Nothing matched — correct, but only by
    luck that the vocabularies did not overlap. A pitcher with the same line on
    two different days WOULD have matched the wrong game."""
    from syndicate.features.shared.kalshi_board_join import REASON_WOULD_MATCH_WRONG_DATE

    market = _kalshi(
        title="Lake Bachar: 6+ strikeouts?", ticker="KXMLBKS-26AUG24BACHAR-6"
    )
    row = _row(player="Lake Bachar", line=5.5)
    assert join_kalshi_to_board([market], [row], selected_date="2026-08-24")["matched"] == 1
    stale = join_kalshi_to_board([market], [row], selected_date="2026-08-22")
    assert stale["matched"] == 0
    # The player, market and line all matched -- ONLY the date disagreed, and
    # that is a different diagnosis from a market nothing on the board pairs.
    assert stale["reasons"][REASON_WOULD_MATCH_WRONG_DATE] == 1


def test_a_wrong_date_and_a_wrong_key_are_counted_separately():
    """The ordering bug that cost a whole diagnostic cycle.

    The date check used to run FIRST, so `market_closes_on_another_date: 213`
    swallowed every market before anything could report whether the names
    agreed -- one wrong assumption hiding another. Refusing late means one run
    answers both questions.
    """
    from syndicate.features.shared.kalshi_board_join import (
        REASON_WOULD_MATCH_WRONG_DATE,
        REASON_WRONG_DATE,
    )

    pairs = _kalshi(
        title="Lake Bachar: 6+ strikeouts?", ticker="KXMLBKS-26AUG24BACHAR-6"
    )
    unpaired = _kalshi(
        title="Nobody Here: 6+ strikeouts?", ticker="KXMLBKS-26AUG24NOBODY-6"
    )
    report = join_kalshi_to_board(
        [pairs, unpaired], [_row(player="Lake Bachar", line=5.5)], selected_date="2026-08-22"
    )
    assert report["reasons"][REASON_WOULD_MATCH_WRONG_DATE] == 1
    assert report["reasons"][REASON_WRONG_DATE] == 1


def test_close_time_is_a_settlement_deadline_and_must_not_date_the_market():
    """THE BUG THAT COST A WHOLE SLATE, reproduced from the production reading.

        ticker  KXMLBHR-26AUG242140MINATH-MINBBUXTON25-2
        open    2026-08-23T23:11:00Z
        close   2026-08-28T01:40:00Z      <- FOUR DAYS after the game
        expiration 2026-08-28T01:40:00Z

    Kalshi closes a market days after the event so late settlement data can
    land. The join compared `close_time[:10]` against the slate date, so it
    refused everything -- `matched=0 reasons={'market_closes_on_another_date':
    190}`, on every build for hours, straight through a live slate.

    The game is on the 24th and this must match on the 24th, with a
    `close_time` four days later sitting right there in the market.
    """
    market = _kalshi(
        title="Lake Bachar: 6+ strikeouts?",
        ticker="KXMLBKS-26AUG242140MINATH-BACHAR-6",
        close_time="2026-08-28T01:40:00Z",
    )
    row = _row(player="Lake Bachar", line=5.5)
    assert join_kalshi_to_board([market], [row], selected_date="2026-08-24")["matched"] == 1


def test_a_wnba_ticker_without_a_start_time_still_dates():
    """Two ticker shapes are in production and only the date is common to both.

    `KXWNBAPTS-26AUG23LVTOR-TORJALLEMAND22-15` has no `HHMM` after the date;
    `KXMLBHR-26AUG242140MINATH-...` does. A parser that required the time would
    have dated every MLB market and no WNBA one -- and WNBA was the slate this
    was built for.
    """
    market = _kalshi(
        title="Julie Allemand: 15+ points",
        series="KXWNBAPTS",
        ticker="KXWNBAPTS-26AUG23LVTOR-TORJALLEMAND22-15",
    )
    row = _row(player="Julie Allemand", line=14.5, market="player_points", sport="wnba")
    assert join_kalshi_to_board([market], [row], selected_date="2026-08-23")["matched"] == 1


def test_no_selected_date_skips_the_check_rather_than_guessing():
    """A caller that does not know the slate date gets the old behaviour, not a
    silent filter."""
    market = _kalshi(title="Lake Bachar: 6+ strikeouts?")
    assert join_kalshi_to_board([market], [_row(player="Lake Bachar", line=5.5)])["matched"] == 1


def test_an_undatable_ticker_is_refused_by_name_never_dated_from_close_time():
    """No fallback. Falling back to `close_time` would reinstate the bug, and
    would do it silently on exactly the markets we understand least."""
    from syndicate.features.shared.kalshi_board_join import REASON_UNDATABLE

    market = _kalshi(
        title="Lake Bachar: 6+ strikeouts?",
        ticker="KXMLBKS-NOTADATE-6",
        # A `close_time` that WOULD have matched, so a fallback would show up
        # as a match rather than as this refusal.
        close_time="2026-08-24T02:10:00Z",
    )
    report = join_kalshi_to_board(
        [market], [_row(player="Lake Bachar", line=5.5)], selected_date="2026-08-24"
    )
    assert report["matched"] == 0
    assert report["reasons"][REASON_UNDATABLE] == 1


# --- multi-sport, via the catalogue ----------------------------------------


def test_a_board_row_spelled_the_old_way_still_joins():
    """`market_keys` knows `pitcher_strikeouts` IS `strikeouts` (#224).

    Canonicalising the board row means the aliases live in the module that owns
    them. An alias tuple in the join was a second place for the two vocabularies
    to drift apart -- which is the exact failure this join exists to avoid.
    """
    market = _kalshi(title="Andrew Abbott: 7+ strikeouts?")
    for spelling in ("strikeouts", "pitcher_strikeouts"):
        report = join_kalshi_to_board([market], [_row(market=spelling)])
        assert report["matched"] == 1, spelling


def test_a_home_run_market_joins_without_this_module_naming_the_sport():
    """The point of routing through the catalogue: one registry line per series,
    and the market vocabulary comes from `market_keys`."""
    market = _kalshi(
        series="KXMLBHR",
        title="Pete Crow-Armstrong: 2+ home runs?",
        ticker="KXMLBHR-26AUG24PCA-2",
    )
    report = join_kalshi_to_board(
        [market], [_row(market="batter_home_runs", player="Pete Crow-Armstrong", line=1.5)]
    )
    assert report["matched"] == 1


def test_a_game_line_is_refused_because_its_title_names_no_game():
    """A player prop names a human, and a human plays one game a day. A total
    names neither team, so pairing it needs `event_ticker` mapped to our event
    id -- which does not exist. A total joined to the wrong game is a
    confidently-priced bet on strangers."""
    from syndicate.features.shared import kalshi_catalogue as cat
    from syndicate.features.shared.kalshi_board_join import REASON_EVENT_UNMATCHED

    cat.SERIES_SPORT["KXTESTTOTAL"] = "mlb"
    try:
        market = _kalshi(series="KXTESTTOTAL", title="Over 7.5 runs scored?")
        report = join_kalshi_to_board([market], [_row()])
        assert report["matched"] == 0
        # Counted separately: this is the SIZE OF THE GAP, not a defect.
        # The reason is now specific -- this fixture's ticker carries a player
        # name where the club codes go, so the event resolves to nothing on our
        # board rather than merely "we have no mapping at all".
        assert report["reasons"][REASON_EVENT_UNMATCHED] == 1
    finally:
        del cat.SERIES_SPORT["KXTESTTOTAL"]


# --------------------------------------------------------------------------
# Game lines: the event identity was in the ticker all along
# --------------------------------------------------------------------------


def _total(ticker="KXTESTTOTAL-26AUG242140MINATH-8", **kw):
    """A real Kalshi total. The TITLE grammar is the one this file already
    carried from production (`Over 7.5 runs scored?`); the TICKER is the shape
    measured 2026-08-23T23:51Z. Neither is invented here -- a fixture that
    guesses at Kalshi's wording tests only my imagination, which is how three
    game-date tests passed while production matched zero."""
    market = {
        "ticker": ticker,
        "series": "KXTESTTOTAL",
        "title": "Over 7.5 runs scored?",
        "yes_american": -110,
        "no_american": -110,
    }
    market.update(kw)
    return market


def _game_row(**kw):
    row = {
        "sport": "mlb",
        "event_id": "evt-1",
        "market": "totals",
        "away_team": "MIN",
        "home_team": "ATH",
        "side": "Over",
        "line": 7.5,
    }
    row.update(kw)
    return row


def _with_total_series(fn):
    from syndicate.features.shared import kalshi_catalogue as cat

    cat.SERIES_SPORT["KXTESTTOTAL"] = "mlb"
    try:
        return fn()
    finally:
        cat.SERIES_SPORT.pop("KXTESTTOTAL", None)


def test_game_lines_resolve_but_stay_unpriced_by_default(monkeypatch):
    """The measurement arrives BEFORE the money. The resolver runs on every
    build so the log can answer "would this work?", and the flag decides only
    whether a resolved game may be priced -- the opposite of the first live
    night, where the first measurement was a real order."""
    from syndicate.features.shared.kalshi_board_join import REASON_GAME_LINES_DISABLED

    monkeypatch.delenv("SYNDICATE_KALSHI_GAME_LINES", raising=False)
    report = _with_total_series(
        lambda: join_kalshi_to_board([_total()], [_game_row()], selected_date="2026-08-24")
    )
    assert report["matched"] == 0
    assert report["reasons"][REASON_GAME_LINES_DISABLED] == 1


def test_a_game_we_do_not_have_is_refused_by_its_own_name(monkeypatch):
    """`event_not_on_our_board` is the count that says which club-code ALIASES
    to add -- our `OAK` against Kalshi's `ATH`. It must never soften into a
    best guess."""
    from syndicate.features.shared.kalshi_board_join import REASON_EVENT_UNMATCHED

    monkeypatch.setenv("SYNDICATE_KALSHI_GAME_LINES", "1")
    report = _with_total_series(
        lambda: join_kalshi_to_board(
            [_total(ticker="KXTESTTOTAL-26AUG242140NYYBOS-8")],
            [_game_row()],
            selected_date="2026-08-24",
        )
    )
    assert report["matched"] == 0
    assert report["reasons"][REASON_EVENT_UNMATCHED] == 1


def test_a_doubleheader_is_refused_rather_than_guessed(monkeypatch):
    """Two real games behind one code pair. A coin flip between them is worse
    than no bet, because it looks exactly like a bet."""
    from syndicate.features.shared.kalshi_board_join import REASON_EVENT_AMBIGUOUS

    monkeypatch.setenv("SYNDICATE_KALSHI_GAME_LINES", "1")
    report = _with_total_series(
        lambda: join_kalshi_to_board(
            [_total()],
            [_game_row(event_id="evt-1"), _game_row(event_id="evt-2")],
            selected_date="2026-08-24",
        )
    )
    assert report["matched"] == 0
    assert report["reasons"][REASON_EVENT_AMBIGUOUS] == 1


def test_the_game_line_flag_actually_changes_behaviour(monkeypatch):
    """Reachability before correctness: `off != on`. Four inert features in one
    session were caught by this check and by nothing else."""
    from syndicate.features.shared.kalshi_board_join import REASON_GAME_LINES_DISABLED

    monkeypatch.delenv("SYNDICATE_KALSHI_GAME_LINES", raising=False)
    off = _with_total_series(
        lambda: join_kalshi_to_board([_total()], [_game_row()], selected_date="2026-08-24")
    )
    monkeypatch.setenv("SYNDICATE_KALSHI_GAME_LINES", "1")
    on = _with_total_series(
        lambda: join_kalshi_to_board([_total()], [_game_row()], selected_date="2026-08-24")
    )
    assert off["reasons"].get(REASON_GAME_LINES_DISABLED) == 1
    assert on["reasons"].get(REASON_GAME_LINES_DISABLED) is None


def test_only_distinct_games_are_considered(monkeypatch):
    """The board carries one row per market per game, so feeding every row in
    would make an ordinary slate look like a doubleheader."""
    monkeypatch.setenv("SYNDICATE_KALSHI_GAME_LINES", "1")
    rows = [
        _game_row(market="totals", line=7.5),
        _game_row(market="spreads", line=-1.5),
        _game_row(market="h2h", line=0.0),
    ]
    report = _with_total_series(
        lambda: join_kalshi_to_board([_total()], rows, selected_date="2026-08-24")
    )
    from syndicate.features.shared.kalshi_board_join import REASON_EVENT_AMBIGUOUS

    assert report["reasons"].get(REASON_EVENT_AMBIGUOUS) is None


# --------------------------------------------------------------------------
# Club-code aliases: ATH vs OAK, CWS vs CHW
# --------------------------------------------------------------------------


def test_a_club_alias_still_matches_the_game(monkeypatch):
    """MEASURED 2026-08-24: `event_not_on_our_board: 66`.

    Kalshi writes `CWS` where our board may write `CHW`, and `ATH` where it may
    write `OAK`. Comparing the raw concatenation calls those different games
    and refuses a real match. Resolution goes through `team_aliases`, the
    repo's EXISTING club resolver, rather than a second table -- two
    normalisers that disagree about one club is a silent mismatch nobody sees.
    """
    from syndicate.features.shared.kalshi_catalogue import match_event_blob

    ours = [{"event_id": "e1", "away_team": "TEX", "home_team": "CHW"}]
    assert match_event_blob("TEXCWS", ours, sport="mlb")["status"] == "ok"


def test_the_sport_decides_which_club_map_is_used():
    """`WSH` is the Nationals in mlb and the Mystics in wnba. Resolving against
    the wrong map is how a bet lands on the wrong league's game."""
    from syndicate.features.shared.kalshi_catalogue import match_event_blob

    ours = [{"event_id": "e1", "away_team": "TEX", "home_team": "CHW"}]
    # The right map pairs it; a sport whose map has neither club must not.
    assert match_event_blob("TEXCWS", ours, sport="mlb")["status"] == "ok"
    assert match_event_blob("TEXCWS", ours, sport="wnba")["status"] == "no_match"


def test_an_alias_match_still_refuses_the_wrong_game():
    """Widening the matcher must not widen what it will PAIR."""
    from syndicate.features.shared.kalshi_catalogue import match_event_blob

    ours = [{"event_id": "e1", "away_team": "TEX", "home_team": "CHW"}]
    assert match_event_blob("NYYBOS", ours, sport="mlb")["status"] == "no_match"


def test_an_alias_match_still_refuses_a_doubleheader():
    """Two real games behind one code pair stays a refusal, aliases or not."""
    from syndicate.features.shared.kalshi_catalogue import match_event_blob

    ours = [
        {"event_id": "e1", "away_team": "TEX", "home_team": "CHW"},
        {"event_id": "e2", "away_team": "TEX", "home_team": "CHW"},
    ]
    assert match_event_blob("TEXCWS", ours, sport="mlb")["status"] == "ambiguous"


def test_an_unresolvable_club_on_our_side_is_skipped_not_matched_loosely():
    """An unresolvable name is not evidence. Matching on it would pair a game
    we cannot even identify."""
    from syndicate.features.shared.kalshi_catalogue import match_event_blob

    ours = [{"event_id": "e1", "away_team": "ZZZ", "home_team": "QQQ"}]
    assert match_event_blob("TEXCWS", ours, sport="mlb")["status"] == "no_match"


# --------------------------------------------------------------------------
# Game-line PRICING: the side mapping is the last guard before a wrong bet
# --------------------------------------------------------------------------


@contextlib.contextmanager
def _series_registered(mapping):
    """Add series to `SERIES_SPORT` for one test, then put the table BACK.

    The distinction that matters is between a key the test INVENTED and a key
    the test merely re-asserted. Popping both treats them alike and silently
    unregisters the second: `KXMLBSPREAD` is hand-registered in production
    code, and a helper that popped it left the rest of the pytest process
    running against a table missing the most valuable market on the venue.
    Passing in isolation and failing in the suite is the signature.
    """
    from syndicate.features.shared import kalshi_catalogue as cat

    absent = object()
    before = {key: cat.SERIES_SPORT.get(key, absent) for key in mapping}
    cat.SERIES_SPORT.update(mapping)
    try:
        yield
    finally:
        for key, prior in before.items():
            if prior is absent:
                cat.SERIES_SPORT.pop(key, None)
            else:
                cat.SERIES_SPORT[key] = prior


def _priced(markets, rows, monkeypatch, date="2026-08-24"):
    from syndicate.features.shared import kalshi_catalogue as cat

    monkeypatch.setenv("SYNDICATE_KALSHI_GAME_LINES", "1")
    # RESTORE, never pop. Both of these are now hand-registered in
    # `SERIES_SPORT`, so an unconditional pop DELETES production state for the
    # rest of the pytest process -- which is exactly what happened: this helper
    # ran, popped `KXMLBSPREAD`, and a registration test 200 lines away in
    # another file failed while passing in isolation.
    with _series_registered({"KXMLBSPREAD": "mlb", "KXMLBF5TOTAL": "mlb"}):
        return join_kalshi_to_board(markets, rows, selected_date=date)


def _spread_market(**kw):
    m = {
        "ticker": "KXMLBSPREAD-26AUG241940TEXCWS-TEX4",
        "series": "KXMLBSPREAD",
        "title": "Texas wins by over 3.5 runs?",
        "yes_american": 150,
        "no_american": -170,
    }
    m.update(kw)
    return m


def _tex_cws_rows(market="spreads", line=3.5, sides=("away", "home")):
    """Board rows for TEX @ CHW.

    A SPREAD IS WRITTEN WITH OPPOSITE SIGNS PER SIDE, and this helper used to
    give both sides the same positive line -- which no board does. Measured on
    the served book 2026-08-26, TEX @ CWS: `away line=+1.5 price=-185`,
    `home line=-1.5 price=+155`. The flat fixture is what let the join's
    magnitude-only lookup look correct in tests while pairing every spread with
    the opposite bet in production. A total is NOT signed: it has one line and
    two directions, which is why the signing keys off the market.
    """
    signed = str(market).startswith("spreads")
    return [
        {
            "sport": "mlb",
            "event_id": "e1",
            "market": market,
            # away favoured by `line`, home taking the points.
            "line": (-line if side == "away" else line) if signed else line,
            "side": side,
            "away_team": "TEX",
            "home_team": "CHW",
        }
        for side in sides
    ]


def test_the_named_team_takes_the_yes_quote(monkeypatch):
    """`TEXCWS` is Texas AWAY. "Texas wins by over 3.5" pays on Texas, so the
    AWAY row takes yes (+150) and the home row takes no (-170).

    This is the hop that can produce a real bet on the opposite outcome, so it
    is asserted by side and by price rather than by a count."""
    report = _priced([_spread_market()], _tex_cws_rows(), monkeypatch)
    by_side = {m["board_side"]: m for m in report["matches"]}
    assert by_side["away"]["kalshi_side"] == "yes"
    assert by_side["away"]["kalshi_american"] == 150.0
    assert by_side["home"]["kalshi_side"] == "no"
    assert by_side["home"]["kalshi_american"] == -170.0


def test_a_city_naming_both_clubs_is_refused(monkeypatch):
    """"Chicago" is inside both "chicago cubs" and "chicago white sox". On a
    Cubs-White Sox game it names NEITHER side, and a guess there is a bet on
    the wrong team half the time at a price that looks confident."""
    from syndicate.features.shared.kalshi_board_join import REASON_TEAM_SIDE_UNRESOLVED

    market = _spread_market(
        title="Chicago wins by over 3.5 runs?",
        ticker="KXMLBSPREAD-26AUG241940CHCCWS-CHC4",
    )
    rows = [
        {
            "sport": "mlb",
            "event_id": "e1",
            "market": "spreads",
            "line": 3.5,
            "side": side,
            "away_team": "CHC",
            "home_team": "CHW",
        }
        for side in ("away", "home")
    ]
    report = _priced([market], rows, monkeypatch)
    assert report["matched"] == 0
    assert report["reasons"][REASON_TEAM_SIDE_UNRESOLVED] == 2


def test_a_club_we_cannot_place_is_refused_never_assigned_positionally(monkeypatch):
    """Assuming the first club named is the away side would "work" on most
    games and be wrong on the rest, silently."""
    from syndicate.features.shared.kalshi_board_join import REASON_TEAM_SIDE_UNRESOLVED

    market = _spread_market(title="Nowhere City wins by over 3.5 runs?")
    report = _priced([market], _tex_cws_rows(), monkeypatch)
    assert report["matched"] == 0
    assert report["reasons"][REASON_TEAM_SIDE_UNRESOLVED] == 2


def test_a_total_takes_its_side_from_the_title(monkeypatch):
    """A total names no club, so over/under comes from the title and the board
    row's own direction — not from a team."""
    market = {
        "ticker": "KXMLBF5TOTAL-26AUG241940TEXCWS-7",
        "series": "KXMLBF5TOTAL",
        "title": "First 5 innings: Over 6.5 runs",
        "yes_american": -105,
        "no_american": -115,
    }
    rows = _tex_cws_rows(market="totals_1st_5_innings", line=6.5, sides=("Over", "Under"))
    report = _priced([market], rows, monkeypatch)
    by_side = {m["board_side"]: m for m in report["matches"]}
    assert by_side["over"]["kalshi_side"] == "yes"
    assert by_side["under"]["kalshi_side"] == "no"


def test_a_period_market_is_not_priced_off_the_full_game_row(monkeypatch):
    """`totals_1st_5_innings` and `totals` are different wagers. The event
    index keys on the market, so a first-five total cannot reach a full-game
    row even at the same line."""
    market = {
        "ticker": "KXMLBF5TOTAL-26AUG241940TEXCWS-7",
        "series": "KXMLBF5TOTAL",
        "title": "First 5 innings: Over 6.5 runs",
        "yes_american": -105,
        "no_american": -115,
    }
    rows = _tex_cws_rows(market="totals", line=6.5, sides=("Over",))
    report = _priced([market], rows, monkeypatch)
    assert report["matched"] == 0


# --------------------------------------------------------------------------
# A stale game line is refused BY DATE, not as an unrecognised club code
# --------------------------------------------------------------------------


def test_a_stale_game_line_is_refused_by_DATE_not_as_a_bad_club_code():
    """The two failures must not share a counter.

    `_resolve_event` matches Kalshi's club blob against TODAY'S board, so a
    game line from another date cannot resolve no matter how well we read its
    codes. While the date check sat below the resolver, that made every stale
    game line indistinguishable from an alias we had never written.

    Measured 2026-08-25T16:14:40Z: all 8 sampled "unrecognised" MLB events were
    `ATLMIL` on `26AUG23`, a blob the resolver handles correctly -- the game
    was simply two days over. This asserts the reason is the DATE, and the
    control below proves a genuine alias gap still reports as one.
    """
    from syndicate.features.shared.kalshi_board_join import (
        REASON_EVENT_UNMATCHED,
        REASON_WRONG_DATE,
    )

    # ATLMIL is on the board -- but for a different day than the ticker.
    report = _with_total_series(
        lambda: join_kalshi_to_board(
            [_total(ticker="KXTESTTOTAL-26AUG231910ATLMIL-8")],
            [_game_row(away_team="ATL", home_team="MIL")],
            selected_date="2026-08-25",
        )
    )
    assert report["matched"] == 0
    assert report["reasons"].get(REASON_WRONG_DATE) == 1
    # The whole point: it is NOT counted as a club code we failed to read...
    assert REASON_EVENT_UNMATCHED not in report["reasons"]
    # ...and it does not consume a slot in the alias work list.
    assert report["unmatched_events"] == []


def test_an_alias_gap_ON_TODAYS_DATE_still_reports_as_an_alias_gap():
    """The control for the test above. Refusing stale markets earlier must not
    silence the counter it was crowding out -- an unreadable club code on the
    RIGHT date is still `event_not_on_our_board`, and still samples."""
    from syndicate.features.shared.kalshi_board_join import REASON_EVENT_UNMATCHED

    report = _with_total_series(
        lambda: join_kalshi_to_board(
            [_total(ticker="KXTESTTOTAL-26AUG242140ZZZYYY-8")],
            [_game_row()],
            selected_date="2026-08-24",
        )
    )
    assert report["matched"] == 0
    assert report["reasons"].get(REASON_EVENT_UNMATCHED) == 1
    assert [s["kalshi"] for s in report["unmatched_events"]] == ["ZZZYYY"]


def test_the_event_sample_spends_its_budget_on_DISTINCT_club_codes():
    """One game must not consume the whole alias work list.

    The bound was `len(unmatched_samples) < 8`, which counts MARKETS. A single
    event offers far more than eight (six spreads and two team totals of
    `ATLMIL` took every slot in the 2026-08-25 reading), so a sample built to
    enumerate missing aliases named exactly one code. An alias is written
    against a blob, so the blob is the unit that gets deduplicated.
    """
    from syndicate.features.shared.kalshi_board_join import REASON_EVENT_UNMATCHED

    # Twelve markets: ten off ONE unreadable event, then two others. Under the
    # old market-counted bound the two distinct codes fall off the end.
    markets = [
        _total(ticker=f"KXTESTTOTAL-26AUG242140ZZZYYY-{n}") for n in range(10)
    ]
    markets.append(_total(ticker="KXTESTTOTAL-26AUG242140QQQWWW-8"))
    markets.append(_total(ticker="KXTESTTOTAL-26AUG242140RRRVVV-8"))

    report = _with_total_series(
        lambda: join_kalshi_to_board(markets, [_game_row()], selected_date="2026-08-24")
    )
    # Every market is still COUNTED -- deduplication is of the sample only.
    assert report["reasons"].get(REASON_EVENT_UNMATCHED) == 12
    blobs = [s["kalshi"] for s in report["unmatched_events"]]
    assert blobs == ["ZZZYYY", "QQQWWW", "RRRVVV"]
    assert len(blobs) == len(set(blobs))


def _with_series(mapping, fn):
    """Register series the way production's AUTO_SERIES discovery does.

    Some of these are added at runtime by discovery rather than written into
    the static table (`game_added=171`, 2026-08-25). A test that omits them
    measures `unmapped_series` -- a refusal production does not have -- instead
    of the title grammar it means to test.
    """
    with _series_registered(mapping):
        return fn()



# --------------------------------------------------------------------------
# The grammar work list: which title we could not read, not how many
# --------------------------------------------------------------------------


def test_an_unreadable_title_is_SAMPLED_not_merely_counted():
    """`unreadable_title` names the problem and withholds the fix.

    216 of 883 markets refused this way on 2026-08-25 with the string never
    printed. Guessing at Kalshi's wording is precisely what failed before --
    three grammars written against imagined phrasing matched none of production
    and 302 markets came back unreadable on the first build. The title is in
    the payload the join already holds.
    """
    market = _kalshi(title="Who knows what this says", series="KXMLBGAME")
    report = _with_series(
        {"KXMLBGAME": "mlb"}, lambda: join_kalshi_to_board([market], [_row()])
    )
    assert report["matched"] == 0
    assert report["unreadable_titles"] == [
        {
            "series": "KXMLBGAME",
            "title": "Who knows what this says",
            "ticker": market["ticker"],
        }
    ]


def test_the_title_sample_is_ONE_PER_SERIES():
    """A series shares a grammar, so a second title from it teaches nothing --
    while a first title from a new series is a whole market family. Without
    this, the largest series buries every other, which is how `KXMLBGAME` (the
    moneyline, and the market the rejected live order wanted) stays invisible.
    """
    markets = [
        _kalshi(title=f"unreadable {n}", series="KXMLBSPREAD", ticker=f"KXMLBSPREAD-{n}")
        for n in range(6)
    ]
    markets.append(_kalshi(title="Boston Red Sox?", series="KXMLBGAME"))

    report = _with_series(
        {"KXMLBGAME": "mlb", "KXMLBSPREAD": "mlb"},
        lambda: join_kalshi_to_board(markets, [_row()]),
    )
    # Every market is still counted -- the deduplication is of the sample only.
    assert report["reasons"]["unreadable_title"] == 7
    series = [t["series"] for t in report["unreadable_titles"]]
    assert series == ["KXMLBSPREAD", "KXMLBGAME"]
    # And the moneyline title survived rather than being crowded out.
    assert report["unreadable_titles"][1]["title"] == "Boston Red Sox?"


def test_a_title_the_catalogue_CAN_read_is_not_sampled():
    """The control. A sample that fills up on readable titles is noise."""
    report = join_kalshi_to_board([_kalshi()], [_row(side="Over")])
    assert report["matched"] == 1
    assert report["unreadable_titles"] == []


def test_the_per_series_count_is_COMPLETE_where_the_sample_is_bounded():
    """The sample names the grammar; the count answers "is this family here".

    Measured 2026-08-25T16:56:46Z, JOIN_TITLES returned 10 series and
    `KXMLBGAME` -- the moneyline, the market a rejected live order wanted --
    was not among them. With more than 10 series refusing, that is not evidence
    either way, and the difference between "absent" and "past the cap" decides
    whether there is a grammar to write at all.
    """
    from syndicate.features.shared.kalshi_board_join import REASON_UNREADABLE_TITLE

    markets = []
    for n in range(12):
        markets.append(
            _kalshi(title=f"unreadable {n}", series=f"KXS{n}", ticker=f"KXS{n}-26AUG22X-1")
        )
    # ...and a second refusal for one of them, so the count is not just a set.
    markets.append(_kalshi(title="also unreadable", series="KXS0", ticker="KXS0-26AUG22X-2"))

    report = _with_series(
        {f"KXS{n}": "mlb" for n in range(12)},
        lambda: join_kalshi_to_board(markets, [_row()]),
    )
    assert report["reasons"][REASON_UNREADABLE_TITLE] == 13
    # ONE SAMPLE PER SERIES, not per market: 12 series, 13 refusals.
    assert len(report["unreadable_titles"]) == 12
    assert len({s["series"] for s in report["unreadable_titles"]}) == 12
    # ...the COUNT is not, so a series past the cap is still visible.
    assert len(report["unreadable_by_series"]) == 12
    assert report["unreadable_by_series"]["KXS0"] == 2
    # Sorted by count, so the family that dominates is readable at a glance.
    assert list(report["unreadable_by_series"])[0] == "KXS0"



def test_the_unreadable_sample_is_bounded_and_the_count_still_is_not(monkeypatch):
    """THE CAP, exercised where it actually binds.

    The sibling test above has 12 series against a bound of 40, so it no longer
    reaches the cap and cannot say whether one exists. That matters because the
    bound was RAISED for a reason: at 10 the noisiest families reached it before
    the quiet ones were named, and on 2026-08-25 eight soccer series were
    reported `unreadable_title` (413 markets) while not one soccer TITLE
    appeared in the sample. The gap could be counted and not read.

    Both halves are the point: the sample is bounded so a log line stays
    readable, and the per-series COUNT is not, so a series past the bound is
    still visible by name.
    """
    from syndicate.features.shared.kalshi_board_join import REASON_UNREADABLE_TITLE

    monkeypatch.setattr(mod_join, "MAX_UNREADABLE_SAMPLES", 3)
    markets = [
        _kalshi(title=f"unreadable {n}", series=f"KXQ{n}", ticker=f"KXQ{n}-26AUG22X-1")
        for n in range(9)
    ]
    report = _with_series(
        {f"KXQ{n}": "mlb" for n in range(9)},
        lambda: join_kalshi_to_board(markets, [_row()]),
    )

    assert len(report["unreadable_titles"]) == 3, "the sample must stay bounded"
    assert len(report["unreadable_by_series"]) == 9, "every series must still be NAMED"
    assert report["reasons"][REASON_UNREADABLE_TITLE] == 9


def _tex_dog_rows(line=1.5):
    """The production shape that produced the inversion: TEX is the UNDERDOG.

    Copied from the served board 2026-08-26 (TEX @ CWS): away +1.5, home -1.5.
    """
    return [
        {
            "sport": "mlb",
            "event_id": "e1",
            "market": "spreads",
            "line": line if side == "away" else -line,
            "side": side,
            "away_team": "TEX",
            "home_team": "CHW",
        }
        for side in ("away", "home")
    ]


def test_a_spread_never_pairs_with_the_opposite_handicap(monkeypatch):
    """THE INVERSION THIS FIX EXISTS TO STOP, pinned as a refusal.

    "Texas wins by over 1.5 runs" is TEX -1.5. When the board has TEX at +1.5
    -- Texas taking the points, the OPPOSITE bet -- this market describes a
    margin our board never wrote a row for, so it must pair with NOTHING.

    Before the sign fix the join keyed on the bare magnitude, found the +1.5
    row because 1.5 == 1.5, saw its side (`away`) match the named club, and
    priced it as YES. Measured on the live book: 11 of 11 spread orders were
    stamped with a ticker naming the team they were FADING. Only
    `_side_to_kalshi`'s refusal of `home`/`away` on spreads kept them off the
    venue -- this test is what makes that refusal unnecessary rather than
    load-bearing.
    """
    from syndicate.features.shared.kalshi_board_join import REASON_SPREAD_ORIENTATION

    market = _spread_market(
        title="Texas wins by over 1.5 runs?",
        ticker="KXMLBSPREAD-26AUG241940TEXCWS-TEX2",
    )
    report = _priced([market], _tex_dog_rows(), monkeypatch)

    assert report["matched"] == 0, report["matches"]
    assert report["reasons"][REASON_SPREAD_ORIENTATION] == 2
    # Stated as its own assertion because this is the money question, and a
    # count of zero could be reached by an unrelated refusal.
    assert not [
        m
        for m in report["matches"]
        if m["board_side"] == "away" and m["kalshi_side"] == "yes"
    ]


def test_the_favourites_market_pairs_both_rows_the_right_way_round(monkeypatch):
    """Same slate, the market that DOES describe a bet the board wrote.

    CHW is the home favourite at -1.5, so "Chicago White Sox wins by over 1.5"
    is YES on the home row, and its NO is the away row taking +1.5. One ticker,
    both rows, opposite sides -- and the line carried on each match is the
    BOARD's signed line, so the ticker resolver's index cannot rebuild the
    same +X/-X collision one layer later.
    """
    market = _spread_market(
        title="Chicago White Sox wins by over 1.5 runs?",
        ticker="KXMLBSPREAD-26AUG241940TEXCWS-CHW2",
    )
    report = _priced([market], _tex_dog_rows(), monkeypatch)

    by_side = {m["board_side"]: m for m in report["matches"]}
    assert by_side["home"]["kalshi_side"] == "yes"
    assert by_side["home"]["line"] == -1.5
    assert by_side["away"]["kalshi_side"] == "no"
    assert by_side["away"]["line"] == 1.5


# --------------------------------------------------------------------------
# LANE `venue-join-refusal-visibility` (2026-08-28)
# --------------------------------------------------------------------------


def test_the_refusal_breakdown_is_returned_under_reasons_and_NOT_refusals():
    """The key `portfolio_commit` prints must be the key this function returns.

    MEASURED IN PRODUCTION 2026-08-28, refresh-worker, three consecutive builds:

        KALSHI_BOARD_JOIN markets=11908 board_rows=1326 matched=186 refusals=None
        KALSHI_BOARD_JOIN markets=11908 board_rows=677  matched=0   refusals=None
        KALSHI_BOARD_JOIN markets=11823 board_rows=427  matched=0   refusals=None

    1,140 refused rows on the first of those and not one word about why. The
    log line read `joined.get('refusals')` and this function has never returned
    that key -- the breakdown has always been under `reasons`. So the join
    computed a complete per-reason count on every tick and the caller printed a
    confident `None` over the top of it, for as long as the line has existed.

    That is the difference between "Kalshi lists nothing we bet" and "our join
    is broken", which this module's own docstring says must never share a
    number -- and for the Kalshi half of "why is soccer never executed" it was
    the only instrument there was.

    ASSERTED IN BOTH DIRECTIONS ON PURPOSE. Checking only that `reasons` exists
    would still pass if someone later added a DIFFERENT `refusals` key, leaving
    two names for one idea and the same ambiguity that caused this. There must
    be exactly one.
    """
    out = mod_join.join_kalshi_to_board([], [], selected_date="2026-08-28")
    assert "reasons" in out
    assert "refusals" not in out, (
        "two names for one breakdown is how the caller came to print the wrong one"
    )


def test_the_caller_reads_a_key_the_join_actually_returns():
    """The contract, enforced across the module boundary rather than assumed.

    The bug was not inside either function -- both were individually correct.
    It lived in the SEAM, where `.get()` on an absent key is indistinguishable
    from a callee that genuinely had nothing to say. A unit test on either side
    alone would have passed throughout.
    """
    import inspect

    from pipeline import portfolio_commit

    src = inspect.getsource(portfolio_commit._resolvers_from_markets)
    assert "joined.get(\"reasons\")" in src or "joined.get('reasons')" in src
    assert "refusals={joined.get" not in src, (
        "the log line must not interpolate a key the join does not return"
    )


# --------------------------------------------------------------------------
# Moneylines: `_parse_title` says line None, the h2h index says 0.0
# --------------------------------------------------------------------------
#
# Measured 2026-10-15 on the fleet (lane kalshi-moneyline-board-join): 528
# moneyline-grammar markets, ZERO h2h matches, while the fan-in put Kalshi on
# the board as the best h2h price. The commit's resolvers are built from this
# join, so 72 Kalshi-best soccer h2h rows were refused `venue_not_quoting` and
# 51 NCAAF rows were priced off the aggregator with no ticker (unplaceable).
# Every fixture below goes through `join_kalshi_to_board` end to end and then
# through the resolvers the commit builds, because a helper-level test is how
# the draw grammar shipped inert once already (`ffb7db83`).


def _ml_market(ticker, series, title, yes=-122, no=117, **kw):
    m = {
        "ticker": ticker,
        "series": series,
        "title": title,
        "yes_american": yes,
        "no_american": no,
        "yes_probability": 0.55,
        "no_probability": 0.46,
    }
    m.update(kw)
    return m


def _ml_rows(sport, away, home, event_id="evt-ml", sides=("away", "home"), line=None, market="h2h"):
    return [
        {
            "sport": sport,
            "event_id": event_id,
            "market": market,
            "away_team": away,
            "home_team": home,
            "side": side,
            "line": line,
            "segment": "full",
            "model_edge_pct": 2.0,
            "quote": {"bookmaker": "kalshi", "price": 100},
        }
        for side in sides
    ]


def _soccer_club_names_present() -> bool:
    from syndicate.features.shared.team_aliases import _soccer_alias_to_name

    return bool(_soccer_alias_to_name())


# THE SOCCER CLUB MAP IS BUILT FROM GIT-TRACKED DATA (`data/soccer_source/<league>/.../team_branding/*.csv`,
# `team_aliases._soccer_alias_to_name`). A session worktree opened without `--with-data` has none, every soccer club
# resolves to None and these tests read "event_not_on_our_board" -- an environment, not a matcher, failure (measured
# 2026-12-06: 5 fail in such a worktree, 58 of 58 pass with SYNDICATE_DATA_ROOT pointing at a tree that has data/).
# The fleet has the files. Skipped, with the reason, rather than failing for a checkout that cannot see the input.
_needs_soccer_club_names = pytest.mark.skipif(
    not _soccer_club_names_present(),
    reason="no soccer team_branding data in this checkout (a worktree without --with-data); set SYNDICATE_DATA_ROOT",
)


def _ml_join(markets, rows, monkeypatch, date):
    monkeypatch.setenv("SYNDICATE_KALSHI_GAME_LINES", "1")
    return join_kalshi_to_board(markets, rows, selected_date=date)


def _resolved(report, row):
    from syndicate.features.shared.kalshi_board_join import (
        kalshi_price_resolver,
        kalshi_ticker_resolver,
    )

    matches = report["matches"]
    return kalshi_price_resolver(matches)(row), kalshi_ticker_resolver(matches)(row)


_MIN_ATH_ML = [
    _ml_market("KXMLBGAME-26AUG242140MINATH-MIN", "KXMLBGAME", "Minnesota wins", yes=-122, no=117),
    _ml_market("KXMLBGAME-26AUG242140MINATH-ATH", "KXMLBGAME", "Athletics wins", yes=110, no=-130),
]


def test_mlb_moneyline_each_row_takes_its_own_clubs_contract_on_yes(monkeypatch):
    """The reported repro: "Minnesota wins" against MIN@ATH h2h rows refused
    `no_matching_board_row` with kalshi_key_sample `h2h|minnesota|None`.

    AND THE OTHER CLUB IS NEVER PRICED OFF THIS CONTRACT'S NO LEG. The order
    builder buys YES on whatever ticker an h2h row carries, so an ATH row stamped
    with `-MIN` would buy Minnesota. Each club is matched from its own market,
    in either market order."""
    from syndicate.features.shared.kalshi_board_join import REASON_ML_OTHER_CLUB

    rows = _ml_rows("mlb", "MIN", "ATH")
    for markets in (_MIN_ATH_ML, list(reversed(_MIN_ATH_ML))):
        report = _ml_join(markets, rows, monkeypatch, "2026-08-24")
        assert report["reasons"].get(REASON_NO_BOARD_ROW) is None, report["reasons"]
        pairs = {(m["board_side"], m["kalshi_side"], m["ticker"]) for m in report["matches"]}
        assert pairs == {
            ("away", "yes", "KXMLBGAME-26AUG242140MINATH-MIN"),
            ("home", "yes", "KXMLBGAME-26AUG242140MINATH-ATH"),
        }, pairs
        assert report["reasons"].get(REASON_ML_OTHER_CLUB) == 2
        assert _resolved(report, rows[0]) == (-122, "KXMLBGAME-26AUG242140MINATH-MIN")
        assert _resolved(report, rows[1]) == (110, "KXMLBGAME-26AUG242140MINATH-ATH")


def test_one_clubs_market_alone_leaves_the_other_row_unpriced(monkeypatch):
    market = _MIN_ATH_ML[0]
    rows = _ml_rows("mlb", "MIN", "ATH")
    report = _ml_join([market], rows, monkeypatch, "2026-08-24")
    assert _resolved(report, rows[0]) == (-122, "KXMLBGAME-26AUG242140MINATH-MIN")
    assert _resolved(report, rows[1]) == (None, None)


def test_moneyline_row_with_a_nan_line_still_matches(monkeypatch):
    """NHL h2h rows on the fleet shortlist carry `line: NaN`, not None. NaN keys
    never compare equal, so both the index and the resolver missed them."""
    rows = _ml_rows("mlb", "MIN", "ATH", line=float("nan"))
    report = _ml_join(_MIN_ATH_ML, rows, monkeypatch, "2026-08-24")
    assert len(report["matches"]) == 2
    assert _resolved(report, rows[0]) == (-122, "KXMLBGAME-26AUG242140MINATH-MIN")
    assert _resolved(report, rows[1]) == (110, "KXMLBGAME-26AUG242140MINATH-ATH")


@_needs_soccer_club_names
def test_every_moneyline_match_is_the_leg_the_order_builder_buys(monkeypatch):
    """THE COUPLING TEST for moneylines, twin of `test_kalshi_orders`'s spread
    one. `_side_to_kalshi` derives the leg from the row's side alone (h2h
    home/away/draw -> YES, btts yes/no -> itself), so the join's `kalshi_side`
    must equal that for every match it emits -- or the price we sized and the
    leg we buy are two different bets."""
    from syndicate.features.shared.kalshi_orders import _side_to_kalshi

    btts = _ml_market("KXLALIGABTTS-26OCT30VILESP", "KXLALIGABTTS", "Will both teams score?")
    cases = [
        (_MIN_ATH_ML, _ml_rows("mlb", "MIN", "ATH"), "2026-08-24"),
        (_LALIGA_ML, _laliga_rows(), "2026-10-30"),
        ([btts], _ml_rows("soccer", "Espanyol", "Villarreal", sides=("yes", "no"), market="btts"),
         "2026-10-30"),
    ]
    seen = 0
    for markets, rows, date in cases:
        for match in _ml_join(markets, rows, monkeypatch, date)["matches"]:
            seen += 1
            assert _side_to_kalshi(match["board_side"], match["market"], match["line"]) == (
                match["kalshi_side"]
            ), match
    assert seen == 7


_LALIGA_ML = [
    _ml_market("KXLALIGAGAME-26OCT30VILESP-VIL", "KXLALIGAGAME", "Villarreal wins", yes=-150, no=120),
    _ml_market("KXLALIGAGAME-26OCT30VILESP-ESP", "KXLALIGAGAME", "Espanyol wins", yes=300, no=-400),
    _ml_market("KXLALIGAGAME-26OCT30VILESP-TIE", "KXLALIGAGAME", "Tie is the result", yes=250, no=-320),
]


def _laliga_rows():
    # Soccer: Kalshi writes HOME first (VIL = Villarreal at home).
    return _ml_rows("soccer", "Espanyol", "Villarreal", sides=("home", "away", "draw"))


@_needs_soccer_club_names
def test_soccer_team_win_prices_only_the_named_club_never_the_no_leg(monkeypatch):
    """THREE-WAY. NO on "Villarreal wins" pays on a draw too, so it is NOT the
    Espanyol row's bet. Pricing the other club's row with the NO quote would be
    a confident price on a different contract."""
    rows = _laliga_rows()
    report = _ml_join(_LALIGA_ML[:1], rows, monkeypatch, "2026-10-30")
    pairs = {(m["board_side"], m["kalshi_side"]) for m in report["matches"]}
    assert pairs == {("home", "yes")}, (pairs, report["reasons"])
    home, away, draw = rows
    assert _resolved(report, home) == (-150, "KXLALIGAGAME-26OCT30VILESP-VIL")
    assert _resolved(report, away) == (None, None)
    assert _resolved(report, draw) == (None, None)


@_needs_soccer_club_names
def test_soccer_draw_leg_prices_the_draw_row_yes(monkeypatch):
    """`Tie is the result` -> subject "draw". `_side_for_team` cannot place a
    draw, so it refused `team_side_unresolved`. The draw row takes YES; NO on a
    draw is "either club wins", which no single board row is."""
    rows = _laliga_rows()
    report = _ml_join(_LALIGA_ML, rows, monkeypatch, "2026-10-30")
    pairs = {(m["board_side"], m["kalshi_side"], m["ticker"]) for m in report["matches"]}
    assert pairs == {
        ("home", "yes", "KXLALIGAGAME-26OCT30VILESP-VIL"),
        ("away", "yes", "KXLALIGAGAME-26OCT30VILESP-ESP"),
        ("draw", "yes", "KXLALIGAGAME-26OCT30VILESP-TIE"),
    }, (pairs, report["reasons"])
    home, away, draw = rows
    assert _resolved(report, draw) == (250, "KXLALIGAGAME-26OCT30VILESP-TIE")
    assert _resolved(report, away) == (300, "KXLALIGAGAME-26OCT30VILESP-ESP")


@_needs_soccer_club_names
def test_a_club_code_that_collides_in_its_series_family_refuses(monkeypatch):
    """KXUEL lists `CEL` for Celtic AND Celje, so `build_club_code_names` drops
    it -- and the matcher then fell back to the GLOBAL soccer map, where `CEL`
    is Celta Vigo. On a board carrying Celta Vigo v Feyenoord, Kalshi's Celtic v
    Feyenoord contract resolved onto our game: a bet on the wrong match at a
    confident price. A code the family itself cannot pin down must refuse."""
    from syndicate.features.shared.kalshi_board_join import REASON_EVENT_AMBIGUOUS

    markets = [
        _ml_market("KXUELGAME-26OCT22CELFEY-CEL", "KXUELGAME", "Celtic wins"),
        _ml_market("KXUELGAME-26OCT22CELFEY-FEY", "KXUELGAME", "Feyenoord wins"),
        _ml_market("KXUELGAME-26OCT22CELBET-CEL", "KXUELGAME", "NK Celje wins"),
    ]
    rows = _ml_rows("soccer", "Feyenoord", "Celta Vigo", sides=("home", "away", "draw"))
    report = _ml_join(markets, rows, monkeypatch, "2026-10-22")
    assert report["matches"] == [], report["matches"]
    assert report["reasons"].get(REASON_EVENT_AMBIGUOUS, 0) == 2, report["reasons"]


def test_a_collided_code_is_reported_by_family():
    from syndicate.features.shared.kalshi_board_join import build_club_code_collisions

    markets = [
        _ml_market("KXUELGAME-26OCT22CELFEY-CEL", "KXUELGAME", "Celtic wins"),
        _ml_market("KXUELGAME-26OCT22CELBET-CEL", "KXUELGAME", "NK Celje wins"),
        _ml_market("KXUELGAME-26OCT22CELFEY-FEY", "KXUELGAME", "Feyenoord wins"),
    ]
    assert build_club_code_collisions(markets) == {"KXUEL": {"CEL"}}


@_needs_soccer_club_names
def test_soccer_btts_yes_and_no_rows_take_their_own_legs(monkeypatch):
    """"Will both teams score?" names no club (subject "btts"), so the team
    branch refused it; and its line is None, so the index missed it first. YES
    is the board's `btts|yes`, NO is `btts|no` -- a true two-way contract."""
    market = _ml_market("KXLALIGABTTS-26OCT30VILESP", "KXLALIGABTTS", "Will both teams score?",
                        yes=-130, no=110)
    rows = _ml_rows("soccer", "Espanyol", "Villarreal", sides=("yes", "no"), market="btts")
    report = _ml_join([market], rows, monkeypatch, "2026-10-30")
    pairs = {(m["board_side"], m["kalshi_side"]) for m in report["matches"]}
    assert pairs == {("yes", "yes"), ("no", "no")}, (pairs, report["reasons"])
    assert _resolved(report, rows[0]) == (-130, "KXLALIGABTTS-26OCT30VILESP")
    assert _resolved(report, rows[1]) == (110, "KXLALIGABTTS-26OCT30VILESP")


def test_a_segment_draw_still_refuses_at_the_order_builder():
    """Only the full-game draw is a contract we stamp (`-TIE`, "Tie is the
    result"). "Tie 1st Half" is refused by the catalogue and must not become
    placeable through the order builder's side map either."""
    from syndicate.features.shared.kalshi_orders import OrderBuildError, _side_to_kalshi

    assert _side_to_kalshi("draw", "h2h") == "yes"
    for market in ("h2h_h1", "totals", "spreads", "btts"):
        with pytest.raises(OrderBuildError):
            _side_to_kalshi("draw", market)
