"""Kalshi NBA double-double / triple-double (lane portfolio-monitor, 2026-12-08). `SYNDICATE_KALSHI_NBA_DOUBLES`,
absent = off. 'Jalen Johnson: Double Double' (KXNBA2D) pairs with the board's line-less `player_double_double` row:
board Yes = Kalshi YES, board No = Kalshi NO."""

from __future__ import annotations

import contextlib

import pytest

from syndicate.features.shared import kalshi_catalogue as cat
from syndicate.features.shared.kalshi_board_join import join_kalshi_to_board, kalshi_ticker_resolver

ENV = "SYNDICATE_KALSHI_NBA_DOUBLES"
REGISTER = {"KXNBA2D": "nba", "KXNBA3D": "nba"}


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
    monkeypatch.delenv(ENV, raising=False)
    with _registered():
        yield


def _m(series, title, yes=-117, no=108):
    return {"ticker": f"{series}-26DEC08BOSATL-ATLJJOHNSON1", "series": series, "title": title,
            "event_ticker": f"{series}-26DEC08BOSATL", "yes_american": yes, "no_american": no}


def _rows(market="player_double_double", sides=("No", "Yes"), player="Jalen Johnson"):
    return [{"sport": "nba", "event_id": "e1", "market": market, "line": None, "side": s, "segment": "full",
             "player_name": player, "away_team": "Boston Celtics", "home_team": "Atlanta Hawks"} for s in sides]


def _join(markets, rows):
    return join_kalshi_to_board(markets, rows, selected_date="2026-12-08")


def test_off_the_title_is_unreadable_and_nothing_pairs():
    assert cat.classify_market(_m("KXNBA2D", "Jalen Johnson: Double Double"))["status"] == "refused"
    assert _join([_m("KXNBA2D", "Jalen Johnson: Double Double")], _rows())["matched"] == 0


def test_on_yes_and_no_each_take_their_own_quote(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    rows = _rows()
    rep = _join([_m("KXNBA2D", "Jalen Johnson: Double Double")], rows)
    by = {m["board_side"]: m for m in rep["matches"]}
    assert by["yes"]["kalshi_side"] == "yes" and by["yes"]["kalshi_american"] == -117.0
    assert by["no"]["kalshi_side"] == "no" and by["no"]["kalshi_american"] == 108.0
    ticker = kalshi_ticker_resolver(rep["matches"])
    assert ticker(rows[1]) == "KXNBA2D-26DEC08BOSATL-ATLJJOHNSON1"


def test_on_a_triple_double_never_pairs_a_double_double_row(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    assert _join([_m("KXNBA3D", "Jalen Johnson: Triple Double")], _rows())["matched"] == 0
    assert _join([_m("KXNBA3D", "Jalen Johnson: Triple Double")], _rows("player_triple_double"))["matched"] == 2


def test_on_the_wrong_series_or_another_player_is_refused(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    assert cat.classify_market(_m("KXNBA2D", "Jalen Johnson: Triple Double"))["status"] == "refused"
    assert _join([_m("KXNBA2D", "Jalen Johnson: Double Double")], _rows(player="Jayson Tatum"))["matched"] == 0
