"""Polymarket NBA segment winners, three-way (lane portfolio-monitor, 2026-12-08). `SYNDICATE_POLYMARKET_NBA_SEGMENT_
WINNERS`, absent = off. The venue's shape (fleet slate 12-08): `atc-nba-bos-atl-2026-12-08-fh-bos` / `-fh-atl` /
`-fh-draw`, typed PROP, outcomes ["Yes","No"]. A leg pairs ONLY with the board's `h2h_3_way` row at the same segment."""
from __future__ import annotations

import json

import pytest

from syndicate.features.shared import polymarket_board_join as pm
from tests.test_execute_portfolio import _artifact_env

DATE = "2026-12-08"
ENV = pm.NBA_SEGMENT_WINNERS_ENV


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)


def _m(slug, yes):
    return {"slug": slug, "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_PROP", "outcomes": json.dumps(["Yes", "No"]),
            "outcomePrices": json.dumps([f"{yes:.4f}", f"{1 - yes + 0.02:.2f}"]), "orderPriceMinTickSize": 0.01,
            "minimumTradeQty": 0.01, "orderable": True, "yesLegIndex": 0}


def _legs(seg):
    base = f"atc-nba-bos-atl-{DATE}-{seg}"
    return [_m(f"{base}-bos", 0.58), _m(f"{base}-atl", 0.40), _m(f"{base}-draw", 0.05)]


MARKETS = _legs("fh") + _legs("q1") + _legs("sh") + _legs("q4")


def _row(side, segment="h1", market="h2h_3_way"):
    return {"event_id": "g1", "sport": "nba", "market": market, "side": side, "line": None, "segment": segment,
            "home_team": "Atlanta Hawks", "away_team": "Boston Celtics", "commence_time": "2026-12-09T00:30:00Z"}


def _join(rows):
    return pm.join_polymarket_to_board(MARKETS, rows, selected_date=DATE)


THREE = ("away", "home", "Draw")


def test_off_nothing_pairs():
    assert _join([_row(s) for s in THREE])["matched"] == 0


def test_on_each_leg_takes_its_own_subject(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    rep = _join([_row(s) for s in THREE])
    by = {m["side"]: m for m in rep["matches"]}
    assert by["away"]["polymarket_slug"].endswith("-fh-bos") and by["away"]["polymarket_probability"] == pytest.approx(0.58)
    assert by["home"]["polymarket_slug"].endswith("-fh-atl")
    assert by["Draw"]["polymarket_slug"].endswith("-fh-draw")
    assert {m.get("segment") for m in rep["matches"]} == {"h1"}


def test_on_a_quarter_row_takes_the_quarter_only(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    rep = _join([_row("away", "q1")])
    assert [m["polymarket_slug"] for m in rep["matches"]] == [f"atc-nba-bos-atl-{DATE}-q1-bos"]


def test_on_two_way_segment_h2h_and_full_three_way_never_pair(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    assert _join([_row("away", "h1", market="h2h"), _row("home", "h1", market="h2h")])["matched"] == 0
    assert _join([_row(s, "full") for s in THREE])["matched"] == 0


def test_on_second_half_and_fourth_quarter_stay_refused(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    assert _join([_row(s, "h2") for s in THREE] + [_row(s, "q4") for s in THREE])["matched"] == 0


# ------------------------------------------------------------- the executor
def _req(side="away", segment="h1", slug=f"atc-nba-bos-atl-{DATE}-fh-bos", price=0.58):
    attrs = dict(venue_ticker=slug, sport="nba", market="h2h_3_way", player_name=None, line=None, side=side,
                 home_team="Atlanta Hawks", away_team="Boston Celtics", requested_price=price,
                 requested_stake_dollars=5.0, position_key=f"pk-{side}", selected_date=DATE, venue="polymarket",
                 event_id="g1", book=None, segment=segment, commence_time="2026-12-09T00:30:00Z")
    return type("ThreeWayReq", (), attrs)()


def _exec_row(slug, yes=0.58):
    return {"slug": slug, "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_PROP", "outcomes": ["Yes", "No"],
            "outcomePrices": [f"{yes:.2f}", f"{1 - yes:.2f}"], "orderPriceMinTickSize": "0.01",
            "minimumTradeQty": "0.01", "orderable": True, "yesLegIndex": 0, "yesLegReason": None}


def _resolve(monkeypatch, request, slug, on=True):
    monkeypatch.setenv("SYNDICATE_POLYMARKET_CROSS_TICKS", "0")
    if on:
        monkeypatch.setenv(ENV, "on")
    runner = _artifact_env(monkeypatch, markets=[_exec_row(slug)])
    return runner._polymarket_resolve_market(request)


def test_executor_off_refuses_by_name(monkeypatch, capsys):
    slug = f"atc-nba-bos-atl-{DATE}-fh-bos"
    assert _resolve(monkeypatch, _req(), slug, on=False) is None
    assert "reason=three_way_segment_orders_off" in capsys.readouterr().out


def test_executor_on_takes_yes_on_our_subject(monkeypatch):
    slug = f"atc-nba-bos-atl-{DATE}-fh-bos"
    resolved = _resolve(monkeypatch, _req(), slug)
    assert resolved is not None and resolved[0] == slug and resolved[4] == 0


def test_executor_on_refuses_another_segment_or_subject(monkeypatch, capsys):
    q1 = f"atc-nba-bos-atl-{DATE}-q1-bos"
    assert _resolve(monkeypatch, _req(slug=q1), q1) is None
    assert "reason=three_way_slug_segment_is_not_ours" in capsys.readouterr().out
    atl = f"atc-nba-bos-atl-{DATE}-fh-atl"
    assert _resolve(monkeypatch, _req(slug=atl), atl) is None
