"""Polymarket NHL three-ways and college / NHL team totals (lane portfolio-monitor, 2026-12-08). Absent = off:
`SYNDICATE_POLYMARKET_NHL_THREE_WAY` and `SYNDICATE_POLYMARKET_TEAM_TOTAL_LEAGUES` (ncaab, wncaab, nhl).

Venue shapes on the 12-08 fleet slate: `atc-nhl-veg-mon-2026-12-08-reg-veg` / `-p1-draw` (PROP, Yes/No);
`tsc-nhl-veg-mon-2026-12-08-tt-veg-2pt5` (PROP, Yes/No, Yes = over); `tsc-cbb-...-tt-<club>-fg-<N>pt5` (TOTAL)."""
from __future__ import annotations

import json

import pytest

from syndicate.features.shared import polymarket_board_join as pm
from tests.test_execute_portfolio import _artifact_env

DATE = "2026-12-08"
HOME, AWAY = "Montreal Canadiens", "Vegas Golden Knights"


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    for env in (pm.NHL_THREE_WAY_ENV, pm.TEAM_TOTAL_LEAGUES_ENV, pm.NBA_SEGMENT_WINNERS_ENV, pm.NBA_TEAM_TOTALS_ENV):
        monkeypatch.delenv(env, raising=False)


def _m(slug, yes, kind="PROP", outcomes=("Yes", "No")):
    return {"slug": slug, "sportsMarketTypeV2": f"SPORTS_MARKET_TYPE_{kind}", "outcomes": json.dumps(list(outcomes)),
            "outcomePrices": json.dumps([f"{yes:.4f}", f"{1 - yes + 0.02:.2f}"]), "orderPriceMinTickSize": 0.01,
            "minimumTradeQty": 0.01, "orderable": True, "yesLegIndex": 0}


def _legs(seg):
    base = f"atc-nhl-veg-mon-{DATE}-{seg}"
    return [_m(f"{base}-veg", 0.43), _m(f"{base}-mon", 0.30), _m(f"{base}-draw", 0.27)]


TT = [_m(f"tsc-nhl-veg-mon-{DATE}-tt-veg-{n}pt5", y) for n, y in ((1, 0.84), (2, 0.63), (3, 0.40))] + [
    _m(f"tsc-nhl-veg-mon-{DATE}-tt-mon-2pt5", 0.55)]
MARKETS = _legs("reg") + _legs("p1") + _legs("p2") + TT


def _row(side, market="h2h_3_way", segment="full", line=None, team=None):
    return {"event_id": "n1", "sport": "nhl", "market": market, "side": side, "line": line, "segment": segment,
            "team": team, "home_team": HOME, "away_team": AWAY, "commence_time": "2026-12-09T00:00:00Z"}


def _join(rows, markets=MARKETS):
    return pm.join_polymarket_to_board(markets, rows, selected_date=DATE)


THREE = ("away", "home", "draw")


def test_three_way_off_nothing_pairs():
    assert _join([_row(s) for s in THREE])["matched"] == 0


def test_three_way_regulation_takes_reg_legs_only(monkeypatch):
    monkeypatch.setenv(pm.NHL_THREE_WAY_ENV, "on")
    rep = _join([_row(s) for s in THREE])
    by = {m["side"]: m["polymarket_slug"] for m in rep["matches"]}
    assert by == {"away": f"atc-nhl-veg-mon-{DATE}-reg-veg", "home": f"atc-nhl-veg-mon-{DATE}-reg-mon",
                  "draw": f"atc-nhl-veg-mon-{DATE}-reg-draw"}


def test_three_way_period_takes_its_own_period(monkeypatch):
    monkeypatch.setenv(pm.NHL_THREE_WAY_ENV, "on")
    rep = _join([_row("draw", segment="p2"), _row("away", segment="p1")])
    assert sorted(m["polymarket_slug"] for m in rep["matches"]) == [
        f"atc-nhl-veg-mon-{DATE}-p1-veg", f"atc-nhl-veg-mon-{DATE}-p2-draw"]


def test_three_way_nba_switch_does_not_open_nhl(monkeypatch):
    monkeypatch.setenv(pm.NBA_SEGMENT_WINNERS_ENV, "on")
    assert _join([_row(s) for s in THREE])["matched"] == 0


def test_venue_segment_reader():
    assert pm.venue_three_way_segment("nhl", ["reg", "veg"]) == "full"
    assert pm.venue_three_way_segment("nhl", ["p3", "draw"]) == "p3"
    assert pm.venue_three_way_segment("nhl", ["tt", "veg", "2pt5"]) is None
    assert pm.venue_three_way_segment("nhl", ["reg", "p1", "veg"]) is None


def test_nhl_team_totals_off_then_on_yes_is_over(monkeypatch):
    rows = [_row(s, market="team_totals", line=2.5, team=AWAY) for s in ("over", "under")]
    assert _join(rows)["matched"] == 0
    monkeypatch.setenv(pm.TEAM_TOTAL_LEAGUES_ENV, "nhl")
    by = {m["side"]: m for m in _join(rows)["matches"]}
    assert by["over"]["polymarket_slug"] == f"tsc-nhl-veg-mon-{DATE}-tt-veg-2pt5"
    assert by["over"]["polymarket_probability"] == pytest.approx(0.63)
    assert by["under"]["polymarket_probability"] == pytest.approx(0.39)


def test_nhl_team_totals_each_club_its_own_contract(monkeypatch):
    monkeypatch.setenv(pm.TEAM_TOTAL_LEAGUES_ENV, "nhl")
    rep = _join([_row("over", market="team_totals", line=2.5, team=HOME),
                 _row("over", market="team_totals", line=4.5, team=AWAY)])
    assert [m["polymarket_slug"] for m in rep["matches"]] == [f"tsc-nhl-veg-mon-{DATE}-tt-mon-2pt5"]


def test_college_league_list_opens_only_named_leagues(monkeypatch):
    monkeypatch.setenv(pm.TEAM_TOTAL_LEAGUES_ENV, "ncaab")
    assert pm.team_total_league_on("cbb") and pm.team_total_league_on("ncaab")
    assert not pm.team_total_league_on("wcbb") and not pm.team_total_league_on("nhl")
    assert not pm.team_total_league_on("nba")  # NBA keeps its own switch
    monkeypatch.setenv(pm.TEAM_TOTAL_LEAGUES_ENV, "ncaab,wncaab,mlb")
    assert pm.team_total_league_on("wcbb") and not pm.team_total_league_on("mlb")


def test_college_slug_bucket(monkeypatch):
    parsed = pm.parse_slug(f"tsc-cbb-hou-ala-{DATE}-tt-hou-fg-83pt5")
    assert pm._venue_team_total_bucket(parsed, "totals") is None
    monkeypatch.setenv(pm.TEAM_TOTAL_LEAGUES_ENV, "ncaab")
    assert pm._venue_team_total_bucket(parsed, "totals") == "tt:away"
    row = {"sport": "ncaab", "team": "Alabama Crimson Tide", "home_team": "Alabama Crimson Tide",
           "away_team": "Houston Cougars", "segment": "full"}
    assert pm._board_team_total_bucket(row, "ncaab") == "tt:home"


# ------------------------------------------------------------- the executor
def _req(side="away", segment="full", slug=f"atc-nhl-veg-mon-{DATE}-reg-veg"):
    attrs = dict(venue_ticker=slug, sport="nhl", market="h2h_3_way", player_name=None, line=None, side=side,
                 home_team=HOME, away_team=AWAY, requested_price=0.43, requested_stake_dollars=5.0,
                 position_key=f"pk-{side}", selected_date=DATE, venue="polymarket", event_id="n1", book=None,
                 segment=segment, commence_time="2026-12-09T00:00:00Z")
    return type("ThreeWayReq", (), attrs)()


def _resolve(monkeypatch, request, slug, env=None):
    monkeypatch.setenv("SYNDICATE_POLYMARKET_CROSS_TICKS", "0")
    if env:
        monkeypatch.setenv(env, "on")
    row = {"slug": slug, "sportsMarketTypeV2": "SPORTS_MARKET_TYPE_PROP", "outcomes": ["Yes", "No"],
           "outcomePrices": ["0.43", "0.57"], "orderPriceMinTickSize": "0.01", "minimumTradeQty": "0.01",
           "orderable": True, "yesLegIndex": 0, "yesLegReason": None}
    return _artifact_env(monkeypatch, markets=[row])._polymarket_resolve_market(request)


def test_executor_nhl_off_and_nba_switch_refuse(monkeypatch, capsys):
    slug = f"atc-nhl-veg-mon-{DATE}-reg-veg"
    assert _resolve(monkeypatch, _req(), slug, env=pm.NBA_SEGMENT_WINNERS_ENV) is None
    assert "reason=three_way_segment_orders_off" in capsys.readouterr().out


def test_executor_nhl_on_regulation_and_period(monkeypatch, capsys):
    slug = f"atc-nhl-veg-mon-{DATE}-reg-veg"
    resolved = _resolve(monkeypatch, _req(), slug, env=pm.NHL_THREE_WAY_ENV)
    assert resolved is not None and resolved[0] == slug
    p1 = f"atc-nhl-veg-mon-{DATE}-p1-veg"
    assert _resolve(monkeypatch, _req(slug=p1), p1, env=pm.NHL_THREE_WAY_ENV) is None  # full order, period slug
    assert "reason=three_way_slug_segment_is_not_ours" in capsys.readouterr().out
    assert _resolve(monkeypatch, _req(slug=p1, segment="p1"), p1, env=pm.NHL_THREE_WAY_ENV) is not None


# ------------------------------------------------------- college neutral site
HOU, ALA = "Houston Cougars", "Alabama Crimson Tide"
CBB = [_m(f"tsc-cbb-hou-ala-{DATE}-tt-{club}-fg-{n}pt5", y, kind="TOTAL", outcomes=("Over", "Under"))
       for club, n, y in (("hou", 83, 0.56), ("ala", 72, 0.52), ("ala", 83, 0.10), ("hou", 72, 0.90))]


def _cbb_row(team, line, home, away):
    return {"event_id": "c1", "sport": "ncaab", "market": "team_totals", "side": "over", "line": line,
            "segment": "full", "team": team, "home_team": home, "away_team": away,
            "commence_time": "2026-12-09T00:00:00Z"}


@pytest.mark.parametrize("home,away", [(ALA, HOU), (HOU, ALA)])  # venue order, then our neutral-site swap
def test_college_team_total_keys_on_the_club_either_orientation(monkeypatch, home, away):
    monkeypatch.setenv(pm.TEAM_TOTAL_LEAGUES_ENV, "ncaab")
    rep = _join([_cbb_row(HOU, 83.5, home, away), _cbb_row(ALA, 72.5, home, away),
                 _cbb_row(HOU, 72.5, home, away), _cbb_row(ALA, 83.5, home, away)], markets=CBB)
    got = {(m["team"], m["line"]): m["polymarket_slug"] for m in rep["matches"]}
    assert got == {(HOU, 83.5): f"tsc-cbb-hou-ala-{DATE}-tt-hou-fg-83pt5",
                   (ALA, 72.5): f"tsc-cbb-hou-ala-{DATE}-tt-ala-fg-72pt5",
                   (HOU, 72.5): f"tsc-cbb-hou-ala-{DATE}-tt-hou-fg-72pt5",
                   (ALA, 83.5): f"tsc-cbb-hou-ala-{DATE}-tt-ala-fg-83pt5"}
