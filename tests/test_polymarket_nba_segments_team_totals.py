"""Polymarket NBA halves/quarters and team totals (lane portfolio-monitor, 2026-12-07): both absent = off.

Slugs are the venue's own shapes, read from the fleet slate 12-07."""
from __future__ import annotations

import json

import pytest

from syndicate.features.shared import polymarket_board_join as pm

DATE = "2026-12-07"
SEG = pm.NBA_SEGMENT_LINES_ENV
TT = pm.NBA_TEAM_TOTALS_ENV


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    for name in (SEG, TT, pm.NHL_PERIOD_LINES_ENV):
        monkeypatch.delenv(name, raising=False)


def _m(slug, kind, outcomes, prices):
    return {"slug": slug, "sportsMarketTypeV2": f"SPORTS_MARKET_TYPE_{kind}", "outcomes": json.dumps(list(outcomes)),
            "outcomePrices": json.dumps(list(prices)), "orderPriceMinTickSize": 0.01, "minimumTradeQty": 0.01,
            "orderable": True, "yesLegIndex": 0}


MARKETS = [
    _m("tsc-nba-mia-ind-2026-12-07-fh-114pt5", "TOTAL", ("Over", "Under"), ("0.5100", "0.50")),
    _m("tsc-nba-mia-ind-2026-12-07-q3-57pt5", "TOTAL", ("Over", "Under"), ("0.4600", "0.55")),
    _m("asc-nba-mia-ind-2026-12-07-fh-neg-1pt5", "SPREAD", ("-1.50", "+1.50"), ("0.4000", "0.61")),
    _m("tsc-nba-mia-ind-2026-12-07-228pt5", "TOTAL", ("Over", "Under"), ("0.5000", "0.51")),
    _m("tsc-nba-mia-ind-2026-12-07-tt-ind-fg-115pt5", "TOTAL", ("Over", "Under"), ("0.5500", "0.46")),
    _m("tsc-nba-mia-ind-2026-12-07-tt-mia-fg-115pt5", "TOTAL", ("Over", "Under"), ("0.4400", "0.57")),
    _m("tsc-nba-mia-ind-2026-12-07-tt-bos-fg-110pt5", "TOTAL", ("Over", "Under"), ("0.5000", "0.51")),
]


def _row(market, side, line, segment="full", team=None):
    row = {"event_id": "g1", "sport": "nba", "market": market, "side": side, "line": line, "segment": segment,
           "home_team": "Indiana Pacers", "away_team": "Miami Heat", "commence_time": "2026-12-08T00:00:00Z"}
    if team:
        row["team"] = team
    return row


def _join(rows):
    return pm.join_polymarket_to_board(MARKETS, rows, selected_date=DATE)


def test_off_segment_and_team_total_rows_refuse_as_before():
    rep = _join([_row("totals", "over", 114.5, "h1"), _row("team_totals", "over", 115.5, team="Indiana Pacers")])
    assert rep["matched"] == 0
    assert rep["refusals"].get("board_row_is_a_segment_bet") == 1
    assert rep["refusals"].get("board_market_not_a_game_line") == 1


def test_on_a_half_total_pairs_with_its_own_half_only(monkeypatch):
    monkeypatch.setenv(SEG, "on")
    h1 = [_row("totals", "over", 114.5, "h1"), _row("totals", "under", 114.5, "h1")]
    full = _row("totals", "over", 114.5, "full")
    q3 = _row("totals", "over", 57.5, "q3")
    rep = _join(h1 + [full, q3])
    by = {(m.get("segment"), m["side"]): m for m in rep["matches"]}
    assert by[("h1", "over")]["polymarket_slug"] == "tsc-nba-mia-ind-2026-12-07-fh-114pt5"
    assert by[("h1", "under")]["polymarket_probability"] == pytest.approx(0.50)
    assert by[("q3", "over")]["polymarket_slug"] == "tsc-nba-mia-ind-2026-12-07-q3-57pt5"
    assert not any(m.get("segment") is None and m["line"] == 114.5 for m in rep["matches"])
    price = pm.polymarket_price_resolver(rep["matches"])
    assert price(h1[0]) is not None and price(full) is None


def test_on_a_half_spread_is_signed(monkeypatch):
    monkeypatch.setenv(SEG, "on")
    rep = _join([_row("spreads", "away", -1.5, "h1"), _row("spreads", "home", 1.5, "h1")])
    by = {m["side"]: m for m in rep["matches"]}
    # Miami (first club in the slug) -1.5 is outcome 0; Indiana +1.5 is outcome 1 of the same market.
    assert by["away"]["polymarket_slug"] == by["home"]["polymarket_slug"] == "asc-nba-mia-ind-2026-12-07-fh-neg-1pt5"
    assert by["away"]["polymarket_probability"] == pytest.approx(0.40)
    assert by["home"]["polymarket_probability"] == pytest.approx(0.61)


def test_nba_segment_switch_does_not_admit_nhl_periods(monkeypatch):
    monkeypatch.setenv(SEG, "on")
    assert pm._admitted_period("nhl", "totals", ["p1"]) is None
    assert pm._admitted_period("nba", "totals", ["fh"]) == "h1"
    assert pm._admitted_period("nba", "totals", ["2q"]) == "q2"
    assert pm._admitted_period("nba", "h2h", ["fh"]) is None


def test_on_team_totals_pair_each_club_with_its_own_slug(monkeypatch):
    monkeypatch.setenv(TT, "on")
    ind = [_row("team_totals", s, 115.5, team="Indiana Pacers") for s in ("over", "under")]
    mia = [_row("team_totals", s, 115.5, team="Miami Heat") for s in ("over", "under")]
    rep = _join(ind + mia)
    by = {(m["team"], m["side"]): m for m in rep["matches"]}
    assert by[("Indiana Pacers", "over")]["polymarket_slug"].endswith("-tt-ind-fg-115pt5")
    assert by[("Indiana Pacers", "over")]["polymarket_probability"] == pytest.approx(0.55)
    assert by[("Miami Heat", "over")]["polymarket_slug"].endswith("-tt-mia-fg-115pt5")
    assert by[("Miami Heat", "under")]["polymarket_probability"] == pytest.approx(0.57)
    assert all(m["market"] == "team_totals" and "segment" not in m for m in rep["matches"])
    # The two clubs at one line never share a resolver key, and each board row finds its own club's price.
    price = pm.polymarket_price_resolver(rep["matches"])
    assert price(ind[0]) == by[("Indiana Pacers", "over")]["polymarket_american"]
    assert price(mia[0]) == by[("Miami Heat", "over")]["polymarket_american"] != price(ind[0])
    # A club that is neither side of the fixture (`tt-bos`) is never indexed.
    assert not any("-tt-bos-" in m["polymarket_slug"] for m in rep["matches"])


def test_on_team_total_row_naming_neither_club_refuses(monkeypatch):
    monkeypatch.setenv(TT, "on")
    rep = _join([_row("team_totals", "over", 115.5, team="Boston Celtics")])
    assert rep["matched"] == 0 and rep["refusals"].get("team_total_club_or_segment_unresolved") == 1


def test_team_total_switch_does_not_admit_game_segments(monkeypatch):
    monkeypatch.setenv(TT, "on")
    rep = _join([_row("totals", "over", 114.5, "h1")])
    assert rep["matched"] == 0 and rep["refusals"].get("board_row_is_a_segment_bet") == 1
