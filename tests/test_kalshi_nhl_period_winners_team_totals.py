"""Kalshi NHL period winners (three-way) and NHL team totals (lane portfolio-monitor, 2026-12-08). Absent = off:
`SYNDICATE_KALSHI_NHL_PERIOD_WINNERS`, `SYNDICATE_KALSHI_NHL_TEAM_TOTALS`. Titles from the 12-08 catalogue:
'Vegas wins the 1st period' / '1st period tie' (KXNHL1P..3P), 'Vegas over 5.5 goals scored' (KXNHLTEAMTOTAL)."""
from __future__ import annotations

import contextlib

import pytest

from syndicate.features.shared import kalshi_catalogue as cat
from syndicate.features.shared.kalshi_board_join import join_kalshi_to_board
from syndicate.features.shared.kalshi_orders import OrderBuildError, _side_to_kalshi

REGISTER = {s: "nhl" for s in ("KXNHL1P", "KXNHL2P", "KXNHL3P", "KXNHLTEAMTOTAL")}
HOME, AWAY = "Montreal Canadiens", "Vegas Golden Knights"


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
    for env in (cat.NHL_PERIOD_WINNERS_ENV, cat.NHL_TEAM_TOTALS_ENV, cat.NBA_SEGMENT_WINNERS_ENV, cat.TEAM_TOTALS_ENV):
        monkeypatch.delenv(env, raising=False)
    with _registered():
        yield


def _m(series, suffix, title, yes=150, no=-170):
    return {"ticker": f"{series}-26DEC08VGKMTL-{suffix}", "series": series, "title": title,
            "event_ticker": f"{series}-26DEC08VGKMTL", "yes_american": yes, "no_american": no}


def _rows(market, segment, sides, **kw):
    return [{"sport": "nhl", "event_id": "n1", "market": market, "line": kw.get("line"), "side": s,
             "segment": segment, "team": kw.get("team"), "away_team": AWAY, "home_team": HOME} for s in sides]


PERIOD = [_m("KXNHL1P", "VGK", "Vegas wins the 1st period", yes=160), _m("KXNHL1P", "MTL", "Montreal wins the 1st period"),
          _m("KXNHL1P", "TIE", "1st period tie", yes=190)]


def _join(markets, rows):
    return join_kalshi_to_board(markets, rows, selected_date="2026-12-08")


def test_period_off_refuses():
    assert _join(PERIOD, _rows("h2h_3_way", "p1", ("away", "home", "draw")))["matched"] == 0


def test_period_on_each_leg_its_own_contract(monkeypatch):
    monkeypatch.setenv(cat.NHL_PERIOD_WINNERS_ENV, "on")
    rep = _join(PERIOD, _rows("h2h_3_way", "p1", ("away", "home", "draw")))
    by = {m["board_side"]: m["ticker"] for m in rep["matches"]}
    assert by == {"away": "KXNHL1P-26DEC08VGKMTL-VGK", "home": "KXNHL1P-26DEC08VGKMTL-MTL",
                  "draw": "KXNHL1P-26DEC08VGKMTL-TIE"}
    assert _join(PERIOD, _rows("h2h_3_way", "p2", ("away",)))["matched"] == 0
    assert _join(PERIOD, _rows("h2h_3_way", "full", ("away",)))["matched"] == 0
    assert _side_to_kalshi("draw", "h2h_3_way", None) == "yes"


def test_period_nba_switch_does_not_open_nhl(monkeypatch):
    monkeypatch.setenv(cat.NBA_SEGMENT_WINNERS_ENV, "on")
    assert _join(PERIOD, _rows("h2h_3_way", "p1", ("away", "home", "draw")))["matched"] == 0
    with pytest.raises(OrderBuildError):
        monkeypatch.delenv(cat.NBA_SEGMENT_WINNERS_ENV)
        _side_to_kalshi("draw", "h2h_3_way", None)


TT = [_m("KXNHLTEAMTOTAL", "VGK3", "Vegas over 2.5 goals scored", yes=-120, no=100),
      _m("KXNHLTEAMTOTAL", "MTL3", "Montreal over 2.5 goals scored", yes=110, no=-130)]


def test_team_totals_off_then_on_keyed_on_the_club(monkeypatch):
    rows = _rows("team_totals", "full", ("over", "under"), line=2.5, team=AWAY) + \
        _rows("team_totals", "full", ("over",), line=2.5, team=HOME)
    assert _join(TT, rows)["matched"] == 0
    monkeypatch.setenv(cat.NHL_TEAM_TOTALS_ENV, "on")
    rep = _join(TT, rows)
    got = {(m.get("board_team"), m["board_side"]): m["ticker"] for m in rep["matches"]}
    assert got[(AWAY, "over")].endswith("-VGK3") and got[(AWAY, "under")].endswith("-VGK3")
    assert got[(HOME, "over")].endswith("-MTL3") and len(got) == 3
