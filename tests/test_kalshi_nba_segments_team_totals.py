"""Kalshi NBA half/quarter lines and team totals, each behind its own env (lane portfolio-monitor, 2026-12-06).

`SYNDICATE_KALSHI_NBA_SEGMENT_LINES` lists the NBA 1H/2H/quarter total and spread series as tradeable segments and
reads 'X wins the 1st half by over N points'. `SYNDICATE_KALSHI_TEAM_TOTALS` reads 'X over N (1st half) points scored'
into `team_totals` and pairs it only with the board row whose `team` is that club. Off must be what it always was.
"""

from __future__ import annotations

import contextlib

import pytest

from syndicate.features.shared import kalshi_catalogue as cat
from syndicate.features.shared.kalshi_board_join import (
    _match_key,
    _row_key,
    join_kalshi_to_board,
    kalshi_price_resolver,
    kalshi_ticker_resolver,
)

SEG_ENV = "SYNDICATE_KALSHI_NBA_SEGMENT_LINES"
TT_ENV = "SYNDICATE_KALSHI_TEAM_TOTALS"
REGISTER = {s: "nba" for s in (
    "KXNBATOTAL", "KXNBASPREAD", "KXNBA1HTOTAL", "KXNBA2HTOTAL", "KXNBA1QTOTAL", "KXNBA1HSPREAD", "KXNBA2HSPREAD",
    "KXNBA2QSPREAD", "KXNBATEAMTOTAL", "KXNBA1HTEAMTOTAL")}


@contextlib.contextmanager
def _registered():
    absent = object()
    before = {k: cat.SERIES_SPORT.get(k, absent) for k in REGISTER}
    cat.SERIES_SPORT.update(REGISTER)
    try:
        yield
    finally:
        for k, prior in before.items():
            if prior is absent:
                cat.SERIES_SPORT.pop(k, None)
            else:
                cat.SERIES_SPORT[k] = prior


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SYNDICATE_KALSHI_GAME_LINES", "1")
    monkeypatch.delenv(SEG_ENV, raising=False)
    monkeypatch.delenv(TT_ENV, raising=False)
    with _registered():
        yield


def _m(series, suffix, title, yes=-110, no=-110):
    return {"ticker": f"{series}-26DEC06PHXHOU-{suffix}", "series": series, "title": title,
            "event_ticker": f"{series}-26DEC06PHXHOU", "yes_american": yes, "no_american": no}


def _rows(market, line, segment="full", sides=("over", "under"), **kw):
    return [{"sport": "nba", "event_id": "e1", "market": market, "line": line, "side": s, "segment": segment,
             "away_team": "Phoenix Suns", "home_team": "Houston Rockets", **kw} for s in sides]


def _spread_rows(line, segment):
    # Phoenix (away) favoured by `line`: the away row carries -line, the home row +line.
    return [{"sport": "nba", "event_id": "e1", "market": "spreads", "line": (-line if s == "away" else line),
             "side": s, "segment": segment, "away_team": "Phoenix Suns", "home_team": "Houston Rockets"}
            for s in ("away", "home")]


def _join(markets, rows):
    return join_kalshi_to_board(markets, rows, selected_date="2026-12-06")


# --- segment totals and spreads ----------------------------------------------------------------------------------


def test_off_a_first_half_total_still_refuses_on_the_segment(monkeypatch):
    rep = _join([_m("KXNBA1HTOTAL", "116", "1st Half: Over 115.5 points scored")], _rows("totals", 115.5, "h1"))
    assert rep["matched"] == 0
    assert rep["reasons"].get("segment_has_no_matching_series") == 2


def test_on_a_first_half_total_pairs_with_the_h1_row_only(monkeypatch):
    monkeypatch.setenv(SEG_ENV, "on")
    rows = _rows("totals", 115.5, "h1") + _rows("totals", 115.5, "full")
    rep = _join([_m("KXNBA1HTOTAL", "116", "1st Half: Over 115.5 points scored", yes=-120, no=100)], rows)
    assert rep["matched"] == 2
    by = {(m["board_side"]): m for m in rep["matches"]}
    assert by["over"]["kalshi_side"] == "yes" and by["over"]["kalshi_american"] == -120.0
    assert by["under"]["kalshi_side"] == "no"
    # The full-game row at the same line is refused on the segment, never priced off the half contract.
    assert rep["reasons"].get("segment_has_no_matching_series") == 2
    price = kalshi_price_resolver(rep["matches"])
    assert price(rows[0]) == -120.0 and price(rows[2]) is None


def test_on_a_first_half_spread_title_is_read_and_signed(monkeypatch):
    title = "Phoenix wins the 1st half by over 4.5 points"
    off = _join([_m("KXNBA1HSPREAD", "PHX5", title)], _spread_rows(4.5, "h1"))
    assert off["matched"] == 0 and off["reasons"].get("recognised_but_no_board_market") == 1
    monkeypatch.setenv(SEG_ENV, "on")
    rep = _join([_m("KXNBA1HSPREAD", "PHX5", title, yes=130, no=-150)], _spread_rows(4.5, "h1"))
    by = {m["board_side"]: m for m in rep["matches"]}
    # Phoenix -4.5 is YES on "Phoenix wins by over 4.5"; Houston +4.5 is NO.
    assert by["away"]["kalshi_side"] == "yes" and by["away"]["line"] == -4.5
    assert by["home"]["kalshi_side"] == "no" and by["home"]["line"] == 4.5


def test_a_second_half_title_on_a_first_half_series_is_refused(monkeypatch):
    monkeypatch.setenv(SEG_ENV, "on")
    verdict = cat.classify_market(_m("KXNBA1HSPREAD", "PHX5", "Phoenix wins the 2nd half by over 4.5 points"))
    assert verdict["status"] == "refused" and verdict["reason"] == cat.REASON_TITLE_SERIES_SEGMENT


def test_a_quarter_spread_pairs_with_its_quarter_row(monkeypatch):
    title = "Phoenix wins 2Q by over 2.5 points"
    assert _join([_m("KXNBA2QSPREAD", "PHX3", title)], _spread_rows(2.5, "q2"))["matched"] == 0
    monkeypatch.setenv(SEG_ENV, "on")
    assert _join([_m("KXNBA2QSPREAD", "PHX3", title)], _spread_rows(2.5, "q2"))["matched"] == 2


def test_segment_table_is_untouched_when_off():
    for series in ("KXNBA1HTOTAL", "KXNBA2QSPREAD", "KXNBA1HTEAMTOTAL"):
        assert cat.segment_for_series(series) is None


# --- team totals -------------------------------------------------------------------------------------------------


def _team_rows(line, segment="full"):
    return [{"sport": "nba", "event_id": "e1", "market": "team_totals", "line": line, "side": s, "segment": segment,
             "team": team, "away_team": "Phoenix Suns", "home_team": "Houston Rockets"}
            for team in ("Phoenix Suns", "Houston Rockets") for s in ("over", "under")]


def test_off_team_totals_keep_refusing_as_before():
    rep = _join([_m("KXNBATEAMTOTAL", "PHX99", "Phoenix over 98.5 points scored")], _team_rows(98.5))
    assert rep["matched"] == 0
    assert rep["reasons"].get("recognised_but_no_board_market") == 1


def test_on_a_team_total_prices_only_the_named_clubs_rows(monkeypatch):
    monkeypatch.setenv(TT_ENV, "on")
    rows = _team_rows(98.5)
    rep = _join([_m("KXNBATEAMTOTAL", "PHX99", "Phoenix over 98.5 points scored", yes=-105, no=-115)], rows)
    assert rep["matched"] == 2
    assert {m["board_team"] for m in rep["matches"]} == {"Phoenix Suns"}
    by = {m["board_side"]: m for m in rep["matches"]}
    assert by["over"]["kalshi_side"] == "yes" and by["under"]["kalshi_side"] == "no"
    price, ticker = kalshi_price_resolver(rep["matches"]), kalshi_ticker_resolver(rep["matches"])
    phx_over, hou_over = rows[0], rows[2]
    assert price(phx_over) == -105.0 and ticker(phx_over).endswith("-PHX99")
    # Houston's row at the same line is a different bet and gets neither price nor contract.
    assert price(hou_over) is None and ticker(hou_over) is None
    assert _row_key(phx_over) != _row_key(hou_over)


def test_on_a_first_half_team_total_needs_its_h1_row(monkeypatch):
    monkeypatch.setenv(TT_ENV, "on")
    title = "Phoenix over 55.5 1st half points scored"
    rep = _join([_m("KXNBA1HTEAMTOTAL", "PHX56", title)], _team_rows(55.5, "h1") + _team_rows(55.5, "full"))
    assert rep["matched"] == 2
    assert all(m["board_team"] == "Phoenix Suns" for m in rep["matches"])
    assert rep["reasons"].get("segment_has_no_matching_series") == 2


def test_a_half_title_on_the_full_game_team_total_series_is_refused(monkeypatch):
    monkeypatch.setenv(TT_ENV, "on")
    verdict = cat.classify_market(_m("KXNBATEAMTOTAL", "PHX56", "Phoenix over 55.5 1st half points scored"))
    assert verdict["reason"] == cat.REASON_TITLE_SERIES_SEGMENT


def test_a_team_total_row_without_a_team_is_refused(monkeypatch):
    monkeypatch.setenv(TT_ENV, "on")
    rows = [{k: v for k, v in r.items() if k != "team"} for r in _team_rows(98.5)[:2]]
    rep = _join([_m("KXNBATEAMTOTAL", "PHX99", "Phoenix over 98.5 points scored")], rows)
    assert rep["matched"] == 0 and rep["reasons"].get("team_side_unresolved") == 2


def test_key_slot_off_is_the_player_slot_as_before():
    row = _team_rows(98.5)[0]
    assert _row_key(row)[2] == ""
    assert _match_key({"board_event_id": "e1", "market": "team_totals", "line": 98.5, "board_side": "over",
                       "series": "KXNBA", "board_team": "Phoenix Suns"})[2] == ""


def test_a_game_total_title_is_never_read_as_a_team_total(monkeypatch):
    monkeypatch.setenv(TT_ENV, "on")
    monkeypatch.setenv(SEG_ENV, "on")
    for series, title in (("KXNBATOTAL", "Full Game: Over 230.5 points scored"),
                          ("KXNBA1HTOTAL", "1st Half: Over 115.5 points scored")):
        verdict = cat.classify_market(_m(series, "231", title))
        assert verdict["status"] == "ok" and verdict["market"] != "team_totals" and verdict["subject"] is None


def _la_spread_rows():
    return [{"sport": "nba", "event_id": "e1", "market": "spreads", "line": (-4.5 if s == "away" else 4.5),
             "side": s, "segment": "full", "away_team": "Los Angeles Lakers", "home_team": "Los Angeles Clippers"}
            for s in ("away", "home")]


def _la_market(title):
    return {"ticker": "KXNBASPREAD-26DEC06LALLAC-LAL5", "series": "KXNBASPREAD", "title": title,
            "event_ticker": "KXNBASPREAD-26DEC06LALLAC", "yes_american": 120, "no_american": -140}


def test_city_initial_resolves_only_when_on(monkeypatch):
    title = "Los Angeles L wins by over 4.5 points"
    off = join_kalshi_to_board([_la_market(title)], _la_spread_rows(), selected_date="2026-12-06")
    assert off["matched"] == 0 and off["reasons"].get("team_side_unresolved") == 2
    monkeypatch.setenv(cat.CITY_INITIAL_NAMES_ENV, "on")
    rep = join_kalshi_to_board([_la_market(title)], _la_spread_rows(), selected_date="2026-12-06")
    by = {m["board_side"]: m for m in rep["matches"]}
    assert by["away"]["kalshi_side"] == "yes" and by["home"]["kalshi_side"] == "no"


def test_city_initial_matching_both_clubs_still_refuses(monkeypatch):
    from syndicate.features.shared.kalshi_board_join import _side_for_team

    monkeypatch.setenv(cat.CITY_INITIAL_NAMES_ENV, "on")
    res = {"away_team": "Los Angeles Lakers", "home_team": "Los Angeles Lions"}
    assert _side_for_team("Los Angeles L", res, sport="nba") is None
