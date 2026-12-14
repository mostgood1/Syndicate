"""Kalshi NBA segment winners, three-way (lane portfolio-monitor, 2026-12-08). `SYNDICATE_KALSHI_NBA_SEGMENT_WINNERS`,
absent = off. 'Phoenix wins the 1st half' / 'Tie in the 1st half' pair ONLY with the board's `h2h_3_way` row at that
segment (a tie is NO for both clubs), never the two-way `h2h`; KXNBA2H and KXNBA4Q stay refused."""

from __future__ import annotations

import contextlib

import pytest

from syndicate.features.shared import kalshi_catalogue as cat
from syndicate.features.shared.kalshi_board_join import join_kalshi_to_board
from syndicate.features.shared.kalshi_orders import OrderBuildError, _side_to_kalshi

ENV = "SYNDICATE_KALSHI_NBA_SEGMENT_WINNERS"
REGISTER = {s: "nba" for s in ("KXNBA1H", "KXNBA2H", "KXNBA1Q", "KXNBA4Q")}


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
    monkeypatch.delenv(ENV, raising=False)
    with _registered():
        yield


def _m(series, suffix, title, yes=150, no=-170):
    return {"ticker": f"{series}-26DEC06PHXHOU-{suffix}", "series": series, "title": title,
            "event_ticker": f"{series}-26DEC06PHXHOU", "yes_american": yes, "no_american": no}


def _rows(market, segment, sides):
    return [{"sport": "nba", "event_id": "e1", "market": market, "line": None, "side": s, "segment": segment,
             "away_team": "Phoenix Suns", "home_team": "Houston Rockets"} for s in sides]


THREE = ("away", "home", "Draw")


def _markets(series="KXNBA1H", unit="1st half", tie="Tie in the 1st half"):
    return [_m(series, "PHX", f"Phoenix wins the {unit}", yes=-130), _m(series, "HOU", f"Houston wins the {unit}", yes=110),
            _m(series, "TIE", tie, yes=1800)]


def _join(markets, rows):
    return join_kalshi_to_board(markets, rows, selected_date="2026-12-06")


def test_off_every_leg_still_refuses():
    rep = _join(_markets(), _rows("h2h_3_way", "h1", THREE))
    assert rep["matched"] == 0
    for title in ("Phoenix wins the 1st half", "Tie in the 1st half", "1st quarter tie"):
        assert cat.classify_market(_m("KXNBA1H", "X", title))["status"] == "refused"


def test_on_each_leg_buys_yes_on_its_own_contract(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    rep = _join(_markets(), _rows("h2h_3_way", "h1", THREE))
    by = {m["board_side"]: m for m in rep["matches"]}
    assert set(by) == {"away", "home", "draw"} and rep["matched"] == 3
    assert by["away"]["ticker"].endswith("-PHX") and by["away"]["kalshi_american"] == -130.0
    assert by["home"]["ticker"].endswith("-HOU") and by["home"]["kalshi_american"] == 110.0
    assert by["draw"]["ticker"].endswith("-TIE")
    assert all(m["kalshi_side"] == "yes" and m["market"] == "h2h_3_way" for m in rep["matches"])


def test_on_a_two_way_segment_moneyline_is_never_paired(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    rep = _join(_markets(), _rows("h2h", "h1", ("away", "home")))
    assert rep["matched"] == 0


def test_on_the_full_game_three_way_is_refused_on_the_segment(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    assert _join(_markets(), _rows("h2h_3_way", "full", THREE))["matched"] == 0


def test_on_a_quarter_pairs_with_its_quarter_row(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    rep = _join(_markets("KXNBA1Q", "1st quarter", "1st quarter tie"), _rows("h2h_3_way", "q1", THREE))
    assert rep["matched"] == 3


def test_on_second_half_and_fourth_quarter_stay_refused(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    assert _join(_markets("KXNBA2H", "2nd half", "Tie in the 2nd half"), _rows("h2h_3_way", "h2", THREE))["matched"] == 0
    assert _join(_markets("KXNBA4Q", "4th quarter", "4th quarter tie"), _rows("h2h_3_way", "q4", THREE))["matched"] == 0


def test_on_a_spread_title_on_the_winner_series_is_not_read_as_a_winner(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    verdict = cat.classify_market(_m("KXNBA1H", "X", "Phoenix wins the 1st half by over 4.5 points"))
    assert verdict.get("market") != "h2h_3_way"


def test_order_side_is_yes_only_while_on(monkeypatch):
    for side in ("home", "away", "draw"):
        with pytest.raises(OrderBuildError):
            _side_to_kalshi(side, "h2h_3_way")
    monkeypatch.setenv(ENV, "on")
    assert {_side_to_kalshi(s, "h2h_3_way") for s in ("home", "away", "draw")} == {"yes"}
