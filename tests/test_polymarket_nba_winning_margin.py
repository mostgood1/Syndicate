"""Polymarket NBA winning margin (lane portfolio-monitor, 2026-12-08). `SYNDICATE_POLYMARKET_NBA_WINNING_MARGIN`,
absent = off. Venue shape (12-08): `astatc-nba-bos-atl-2026-12-08-wm-bos-1-5` .. `-wm-atl-21p`, PROP, Yes/No."""
from __future__ import annotations

import json

import pytest

from syndicate.features.shared import polymarket_board_join as pm
from tests.test_execute_portfolio import _artifact_env

DATE = "2026-12-08"
HOME, AWAY = "Atlanta Hawks", "Boston Celtics"


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    monkeypatch.delenv(pm.NBA_WINNING_MARGIN_ENV, raising=False)


def _m(tail, yes):
    return {"slug": f"astatc-nba-bos-atl-{DATE}-wm-{tail}", "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_PROP",
            "outcomes": json.dumps(["Yes", "No"]), "outcomePrices": json.dumps([f"{yes:.4f}", f"{1 - yes + 0.02:.2f}"]),
            "orderPriceMinTickSize": 0.01, "minimumTradeQty": 0.01, "orderable": True, "yesLegIndex": 0}


MARKETS = [_m("bos-1-5", 0.21), _m("bos-6-10", 0.18), _m("bos-21p", 0.13), _m("atl-1-5", 0.15), _m("atl-21p", 0.04)]


def _row(team, lo, hi, side="yes"):
    return {"event_id": "g1", "sport": "nba", "market": "winning_margin", "side": side, "line": None,
            "segment": "full", "team": team, "margin_lo": lo, "margin_hi": hi, "home_team": HOME, "away_team": AWAY,
            "commence_time": "2026-12-09T00:30:00Z"}


def _join(rows):
    return pm.join_polymarket_to_board(MARKETS, rows, selected_date=DATE)


def test_off_nothing_pairs():
    assert _join([_row(AWAY, 1, 5)])["matched"] == 0


def test_on_each_club_and_bucket_its_own_leg(monkeypatch):
    monkeypatch.setenv(pm.NBA_WINNING_MARGIN_ENV, "on")
    rep = _join([_row(AWAY, 1, 5), _row(HOME, 1, 5), _row(AWAY, 21, None), _row(HOME, 21, None, "no"),
                 _row(HOME, 6, 10)])
    got = {(m["team"], m["margin_lo"], m["side"]): (m["polymarket_slug"].split("-wm-")[1], m["polymarket_probability"])
           for m in rep["matches"]}
    assert got == {(AWAY, 1, "yes"): ("bos-1-5", pytest.approx(0.21)), (HOME, 1, "yes"): ("atl-1-5", pytest.approx(0.15)),
                   (AWAY, 21, "yes"): ("bos-21p", pytest.approx(0.13)), (HOME, 21, "no"): ("atl-21p", pytest.approx(0.98))}
    assert all("segment" not in m for m in rep["matches"])


def test_resolver_keys_differ_by_club_and_bucket(monkeypatch):
    monkeypatch.setenv(pm.NBA_WINNING_MARGIN_ENV, "on")
    keys = {pm._resolver_key(dict(_row(t, lo, hi))) for t, lo, hi in ((AWAY, 1, 5), (HOME, 1, 5), (AWAY, 6, 10))}
    assert len(keys) == 3 and None not in keys


def test_bucket_reader():
    p = pm.parse_slug(f"astatc-nba-bos-atl-{DATE}-wm-atl-21p")
    assert pm.venue_winning_margin_bucket(p) == "wm:home:21-p"
    assert pm.venue_winning_margin_bucket(pm.parse_slug(f"astatc-nba-bos-atl-{DATE}-wm-mia-1-5")) is None
    assert pm.venue_winning_margin_bucket(pm.parse_slug(f"astatc-nba-bos-atl-{DATE}-wm-bos-5-1")) is None


def test_executor_refuses_by_name(monkeypatch, capsys):
    slug = f"astatc-nba-bos-atl-{DATE}-wm-bos-1-5"
    attrs = dict(venue_ticker=slug, sport="nba", market="winning_margin", player_name=None, line=None, side="yes",
                 home_team=HOME, away_team=AWAY, requested_price=0.21, requested_stake_dollars=5.0, position_key="pk",
                 selected_date=DATE, venue="polymarket", event_id="g1", book=None, segment="full",
                 commence_time="2026-12-09T00:30:00Z")
    monkeypatch.setenv("SYNDICATE_POLYMARKET_CROSS_TICKS", "0")
    monkeypatch.setenv(pm.NBA_WINNING_MARGIN_ENV, "on")
    row = {"slug": slug, "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_PROP", "outcomes": ["Yes", "No"],
           "outcomePrices": ["0.21", "0.80"], "orderPriceMinTickSize": "0.01", "minimumTradeQty": "0.01",
           "orderable": True, "yesLegIndex": 0, "yesLegReason": None}
    assert _artifact_env(monkeypatch, markets=[row])._polymarket_resolve_market(type("R", (), attrs)()) is None
    assert "reason=winning_margin_order_cannot_check_club_or_bucket" in capsys.readouterr().out
