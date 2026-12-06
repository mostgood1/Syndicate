"""NHL P1-P3 spreads and totals on Kalshi and Polymarket, each behind its own env (lane portfolio-monitor, 2026-12-06).

`SYNDICATE_KALSHI_NHL_PERIOD_LINES` lists KXNHL{1,2,3}P TOTAL/SPREAD as segments p1-p3 and reads their titles.
`SYNDICATE_POLYMARKET_NHL_PERIOD_LINES` indexes `-p1`..`-p3` spreads and totals under their own period and pairs them
only with board rows whose `segment` is that period. Off must be what it always was, except one guard that is
unconditional: a Kalshi NHL period series is never `full`, so it can never pair with a full-game row.

Titles and slugs are the venues' own, read from the fleet 12-06.
"""

from __future__ import annotations

import contextlib
import json

import pytest

from syndicate.features.shared import kalshi_catalogue as cat
from syndicate.features.shared import polymarket_board_join as pm
from syndicate.features.shared.kalshi_board_join import join_kalshi_to_board, kalshi_price_resolver

K_ENV = cat.NHL_PERIOD_LINES_ENV
P_ENV = pm.NHL_PERIOD_LINES_ENV
REGISTER = {s: "nhl" for s in (
    "KXNHLTOTAL", "KXNHLSPREAD", "KXNHL1P", "KXNHL1PTOTAL", "KXNHL2PTOTAL", "KXNHL3PTOTAL",
    "KXNHL1PSPREAD", "KXNHL2PSPREAD", "KXNHL3PSPREAD")}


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
    monkeypatch.delenv(K_ENV, raising=False)
    monkeypatch.delenv(P_ENV, raising=False)
    with _registered():
        yield


# --- Kalshi ------------------------------------------------------------------------------------------------------


def _k(series, suffix, title, yes=-110, no=-110):
    return {"ticker": f"{series}-26DEC07WSHVAN-{suffix}", "series": series, "title": title,
            "event_ticker": f"{series}-26DEC07WSHVAN", "yes_american": yes, "no_american": no}


def _total_rows(line, segment):
    return [{"sport": "nhl", "event_id": "e1", "market": "totals", "line": line, "side": s, "segment": segment,
             "away_team": "Washington Capitals", "home_team": "Vancouver Canucks"} for s in ("over", "under")]


def _spread_rows(line, segment):
    # Washington (away) at -line, Vancouver at +line.
    return [{"sport": "nhl", "event_id": "e1", "market": "spreads", "line": (-line if s == "away" else line),
             "side": s, "segment": segment, "away_team": "Washington Capitals", "home_team": "Vancouver Canucks"}
            for s in ("away", "home")]


def _kjoin(markets, rows):
    return join_kalshi_to_board(markets, rows, selected_date="2026-12-07")


def test_a_period_series_is_never_full_even_with_the_switch_off():
    for series in ("KXNHL1PTOTAL", "KXNHL2PSPREAD", "KXNHL3P"):
        assert cat.segment_for_series(series) is None
    # Whole-game NHL series keep reading `full`.
    for series in ("KXNHLPTS", "KXNHLGOAL", "KXNHLTOTAL", "KXNHLSPREAD", "KXNHLGAME"):
        assert cat.segment_for_series(series) == cat.FULL_GAME_SEGMENT


def test_off_a_period_total_never_pairs_with_a_full_game_total_at_its_line():
    # The defect the marker closes: a full-game 2.5 rung (NHL alt rung rows) priced off the 1st period contract.
    rep = _kjoin([_k("KXNHL1PTOTAL", "3", "1st Period: Over 2.5 goals scored")], _total_rows(2.5, "full"))
    assert rep["matched"] == 0


def test_on_a_period_total_pairs_with_its_own_period_only(monkeypatch):
    monkeypatch.setenv(K_ENV, "on")
    rows = _total_rows(1.5, "p2") + _total_rows(1.5, "p1") + _total_rows(1.5, "full")
    rep = _kjoin([_k("KXNHL2PTOTAL", "2", "2nd Period: Over 1.5 goals scored", yes=-150, no=125)], rows)
    assert rep["matched"] == 2
    by = {m["board_side"]: m for m in rep["matches"]}
    assert by["over"]["kalshi_side"] == "yes" and by["under"]["kalshi_side"] == "no"
    price = kalshi_price_resolver(rep["matches"])
    assert price(rows[0]) == -150.0
    assert price(rows[2]) is None and price(rows[4]) is None


def test_on_a_period_spread_is_read_and_signed(monkeypatch):
    title = "Washington wins 1st Period by over 1.5 goals"
    off = _kjoin([_k("KXNHL1PSPREAD", "WSH2", title)], _spread_rows(1.5, "p1"))
    assert off["matched"] == 0
    monkeypatch.setenv(K_ENV, "on")
    rep = _kjoin([_k("KXNHL1PSPREAD", "WSH2", title, yes=400, no=-600)], _spread_rows(1.5, "p1"))
    by = {m["board_side"]: m for m in rep["matches"]}
    # Washington -1.5 in the 1st is YES on "Washington wins 1st Period by over 1.5"; Vancouver +1.5 is NO.
    assert by["away"]["kalshi_side"] == "yes" and by["away"]["line"] == -1.5
    assert by["home"]["kalshi_side"] == "no" and by["home"]["line"] == 1.5


def test_on_a_title_period_that_disagrees_with_the_series_is_refused(monkeypatch):
    monkeypatch.setenv(K_ENV, "on")
    for series, title in (("KXNHL1PSPREAD", "Washington wins 2nd Period by over 1.5 goals"),
                          ("KXNHL3PTOTAL", "1st Period: Over 1.5 goals scored")):
        verdict = cat.classify_market(_k(series, "X", title))
        assert verdict["status"] == "refused" and verdict["reason"] == cat.REASON_TITLE_SERIES_SEGMENT


def test_on_the_period_winner_stays_refused(monkeypatch):
    # A tied period is NO for both clubs; the board's period h2h refunds the tie. Not one bet.
    monkeypatch.setenv(K_ENV, "on")
    rows = [{"sport": "nhl", "event_id": "e1", "market": "h2h", "line": None, "side": s, "segment": "p1",
             "away_team": "Washington Capitals", "home_team": "Vancouver Canucks"} for s in ("away", "home")]
    rep = _kjoin([_k("KXNHL1P", "WSH", "Washington wins the 1st period")], rows)
    assert rep["matched"] == 0


# --- Polymarket --------------------------------------------------------------------------------------------------

DATE = "2026-12-06"


def _m(slug, kind, outcomes, prices):
    return {"slug": slug, "sportsMarketTypeV2": f"SPORTS_MARKET_TYPE_{kind}", "outcomes": json.dumps(list(outcomes)),
            "outcomePrices": json.dumps(list(prices)), "orderPriceMinTickSize": 0.01, "minimumTradeQty": 0.01,
            "orderable": True, "yesLegIndex": 0}


_MARKETS = [
    _m("tsc-nhl-sj-pit-2026-12-06-p1-1pt5", "TOTAL", ("Over", "Under"), ("0.3300", "0.68")),
    _m("tsc-nhl-sj-pit-2026-12-06-p2-1pt5", "TOTAL", ("Over", "Under"), ("0.4100", "0.60")),
    _m("asc-nhl-sj-pit-2026-12-06-p1-neg-1pt5", "SPREAD", ("-1.50", "+1.50"), ("0.0600", "0.95")),
    _m("atc-nhl-sj-pit-2026-12-06-p1-sj", "PROP", ("Yes", "No"), ("0.3000", "0.71")),
    _m("tsc-nhl-sj-pit-2026-12-06-6pt5", "TOTAL", ("Over", "Under"), ("0.4500", "0.56")),
]


def _prow(market, side, line, segment):
    return {"event_id": "g1", "sport": "nhl", "market": market, "side": side, "line": line, "segment": segment,
            "home_team": "Pittsburgh Penguins", "away_team": "San Jose Sharks", "selected_date": None,
            "commence_time": "2026-12-07T00:00:00Z"}


def _pjoin(rows):
    return pm.join_polymarket_to_board(_MARKETS, rows, selected_date=DATE)


def test_polymarket_off_period_slugs_and_rows_refuse_as_before():
    rep = _pjoin([_prow("totals", "over", 1.5, "p1")])
    assert rep["matched"] == 0
    assert rep["refusals"].get("board_row_is_a_segment_bet") == 1
    assert rep["refusals"].get("segment_market_not_full_game", 0) >= 3


def test_polymarket_on_a_period_total_pairs_with_its_own_period_only(monkeypatch):
    monkeypatch.setenv(P_ENV, "on")
    p1 = [_prow("totals", "over", 1.5, "p1"), _prow("totals", "under", 1.5, "p1")]
    p2_over = _prow("totals", "over", 1.5, "p2")
    full_over = _prow("totals", "over", 1.5, "full")
    rep = _pjoin(p1 + [p2_over, full_over])
    by = {(m["segment"], m["side"]): m for m in rep["matches"]}
    assert by[("p1", "over")]["polymarket_slug"] == "tsc-nhl-sj-pit-2026-12-06-p1-1pt5"
    assert by[("p1", "over")]["polymarket_probability"] == pytest.approx(0.33)
    assert by[("p1", "under")]["polymarket_probability"] == pytest.approx(0.68)
    assert by[("p2", "over")]["polymarket_slug"] == "tsc-nhl-sj-pit-2026-12-06-p2-1pt5"
    # The full-game row at 1.5 has no full-game market at 1.5 and must not take a period one.
    assert not any(m.get("segment") is None and m["line"] == 1.5 for m in rep["matches"])
    price = pm.polymarket_price_resolver(rep["matches"])
    assert price(p1[0]) is not None and price(full_over) is None


def test_polymarket_on_a_period_spread_is_signed(monkeypatch):
    monkeypatch.setenv(P_ENV, "on")
    away = _prow("spreads", "away", -1.5, "p1")
    home = _prow("spreads", "home", 1.5, "p1")
    rep = _pjoin([away, home])
    by = {m["side"]: m for m in rep["matches"]}
    # San Jose (first club in the slug) -1.5 is outcome 0; Pittsburgh +1.5 is outcome 1, same market.
    assert by["away"]["polymarket_slug"] == by["home"]["polymarket_slug"] == "asc-nhl-sj-pit-2026-12-06-p1-neg-1pt5"
    assert by["away"]["polymarket_probability"] == pytest.approx(0.06)
    assert by["home"]["polymarket_probability"] == pytest.approx(0.95)


def test_polymarket_on_period_results_and_other_sports_stay_refused(monkeypatch):
    monkeypatch.setenv(P_ENV, "on")
    rep = _pjoin([_prow("h2h", "away", None, "p1")])
    assert rep["matched"] == 0 and rep["refusals"].get("board_row_is_a_segment_bet") == 1
    assert pm._admitted_period("nba", "totals", ["q1", "60pt5"]) is None
    assert pm._admitted_period("nhl", "totals", ["tt", "sj", "p1", "1pt5"]) is None
    assert pm._admitted_period("nhl", "totals", ["p1", "1pt5"]) == "p1"


# --- Polymarket NBA double-double / triple-double (line-less Yes/No props) ----------------------------------------

DD_ENV = pm.YES_NO_PROP_FAMILIES_ENV
_DD_MARKETS = [
    _m("astatc-nba-pho-hou-2026-12-06-dd-milbri", "PROP", ("Yes", "No"), ("0.2400", "0.77")),
    _m("astatc-nba-pho-hou-2026-12-06-td-milbri", "PROP", ("Yes", "No"), ("0.0200", "0.99")),
]


def _dd_row(market, side, player="Miles Bridges"):
    return {"event_id": "n1", "sport": "nba", "market": market, "side": side, "line": None, "segment": "full",
            "player_name": player, "home_team": "Houston Rockets", "away_team": "Phoenix Suns",
            "selected_date": None, "commence_time": "2026-12-07T00:00:00Z"}


def _dd_join(rows, monkeypatch):
    monkeypatch.setenv(pm.PROP_LEAGUES_ENV, "nba")
    return pm.join_polymarket_to_board(_DD_MARKETS, rows, selected_date=DATE)


def test_dd_off_never_matches(monkeypatch):
    rep = _dd_join([_dd_row("player_double_double", "Yes")], monkeypatch)
    assert rep["matched"] == 0


def test_dd_on_pairs_yes_and_no_with_the_right_family(monkeypatch):
    monkeypatch.setenv(DD_ENV, "on")
    rows = [_dd_row("player_double_double", "Yes"), _dd_row("player_double_double", "No"),
            _dd_row("player_triple_double", "Yes")]
    rep = _dd_join(rows, monkeypatch)
    by = {(m["market"], m["side"]): m for m in rep["matches"]}
    assert by[("player_double_double", "Yes")]["polymarket_slug"].endswith("-dd-milbri")
    assert by[("player_double_double", "Yes")]["polymarket_probability"] == pytest.approx(0.24)
    assert by[("player_double_double", "No")]["polymarket_probability"] == pytest.approx(0.77)
    assert by[("player_triple_double", "Yes")]["polymarket_slug"].endswith("-td-milbri")


def test_dd_on_another_players_row_does_not_take_the_contract(monkeypatch):
    monkeypatch.setenv(DD_ENV, "on")
    rep = _dd_join([_dd_row("player_double_double", "Yes", player="Devin Booker")], monkeypatch)
    assert rep["matched"] == 0


def test_dd_decoder_reads_the_two_token_shape_only_when_on(monkeypatch):
    parsed = pm.parse_slug("astatc-nba-pho-hou-2026-12-06-dd-milbri")
    assert pm._parse_player_prop(parsed, frozenset({"nba"})) is None
    monkeypatch.setenv(DD_ENV, "on")
    assert pm._parse_player_prop(parsed, frozenset({"nba"})) == {
        "market": "player_double_double", "token": "milbri", "line": 0.5}
    # A race-to-N team contract has the same two-token shape and stays out.
    assert pm._parse_player_prop(pm.parse_slug("astatc-nba-mil-uta-2026-12-06-race10-mil"), frozenset({"nba"})) is None


# --- Polymarket soccer player props (anytime scorer, assists, first scorer) ---------------------------------------
# Slugs and players from the fleet slate 12-06/12-07; the competition-code token prefix (`sea`) is the venue's own.

SOC_ENV = pm.SOCCER_PROPS_ENV
_SOC_MARKETS = [
    _m("astatc-sea-ven-sas-2026-12-07-g-seaakoada-gte1", "PROP", ("Yes", "No"), ("0.3600", "0.65")),
    _m("astatc-sea-ven-sas-2026-12-07-g-seaakoada-gte2", "PROP", ("Yes", "No"), ("0.0800", "0.93")),
    _m("astatc-sea-ven-sas-2026-12-07-a-seaarmlau-gte1", "PROP", ("Yes", "No"), ("0.2000", "0.81")),
    _m("astatc-sea-ven-sas-2026-12-07-fgs-seaakoada", "PROP", ("Yes", "No"), ("0.1200", "0.89")),
    _m("astatc-sea-ven-sas-2026-12-07-ga-seaakoada-gte1", "PROP", ("Yes", "No"), ("0.4500", "0.56")),
]


def _soc_row(market, side, player, line=None):
    return {"event_id": "s1", "sport": "soccer", "market": market, "side": side, "line": line, "segment": "full",
            "player_name": player, "home_team": "Venezia", "away_team": "Sassuolo", "league": "serie_a",
            "selected_date": None, "commence_time": "2026-12-07T14:00:00Z"}


@pytest.fixture
def _soccer_clubs(monkeypatch):
    # The club registry that resolves `ven`/`sas` as soccer lives on the fleet's data root; stand in for it here so
    # the test exercises the prop admission, not the registry.
    real = pm._effective_league
    monkeypatch.setattr(pm, "_effective_league",
                        lambda parsed, tokens=None: "soccer" if parsed.get("league") == "sea" else real(parsed, tokens))
    monkeypatch.setattr(pm, "_teams_match", lambda *a, **k: True)


def _soc_join(rows):
    return pm.join_polymarket_to_board(_SOC_MARKETS, rows, selected_date="2026-12-07")


def test_soccer_off_never_matches(_soccer_clubs):
    rep = _soc_join([_soc_row("player_goal_scorer_anytime", "yes", "Akor Jerome Adams")])
    assert rep["matched"] == 0


def test_soccer_on_reads_prefixed_tokens_and_each_family(monkeypatch, _soccer_clubs):
    monkeypatch.setenv(SOC_ENV, "on")
    rows = [_soc_row("player_goal_scorer_anytime", "yes", "Akor Jerome Adams"),
            _soc_row("player_goal_scorer_anytime", "no", "Akor Jerome Adams"),
            _soc_row("player_assists", "over", "Armand Lauriente", line=0.5),
            _soc_row("player_first_goal_scorer", "yes", "Akor Jerome Adams")]
    rep = _soc_join(rows)
    by = {(m["market"], m["side"]): m for m in rep["matches"]}
    assert by[("player_goal_scorer_anytime", "yes")]["polymarket_slug"].endswith("-g-seaakoada-gte1")
    assert by[("player_goal_scorer_anytime", "yes")]["polymarket_probability"] == pytest.approx(0.36)
    assert by[("player_goal_scorer_anytime", "no")]["polymarket_probability"] == pytest.approx(0.65)
    assert by[("player_assists", "over")]["polymarket_slug"].endswith("-a-seaarmlau-gte1")
    assert by[("player_first_goal_scorer", "yes")]["polymarket_slug"].endswith("-fgs-seaakoada")


def test_soccer_on_gte2_and_goal_or_assist_never_price_an_anytime_row(monkeypatch, _soccer_clubs):
    monkeypatch.setenv(SOC_ENV, "on")
    rep = _soc_join([_soc_row("player_goal_scorer_anytime", "yes", "Akor Jerome Adams")])
    assert [m["polymarket_slug"][-14:] for m in rep["matches"]] == ["seaakoada-gte1"]
    assert pm._parse_player_prop(pm.parse_slug("astatc-sea-ven-sas-2026-12-07-ga-seaakoada-gte1")) is None


def test_soccer_prefix_strip_keeps_a_short_plain_token():
    assert pm._strip_soccer_token_prefix("seaakoada") == "akoada"
    assert pm._strip_soccer_token_prefix("lg1amigou") == "amigou"
    assert pm._strip_soccer_token_prefix("joaval") == "joaval"
    assert pm._strip_soccer_token_prefix("lalxyz") == "lalxyz"


# --- Polymarket NHL club saves (`saves-<club>` vs the NHL owner's `team_total_saves` rows) ------------------------

_SAVES_MARKETS = [
    _m("astatc-nhl-sj-pit-2026-12-06-saves-pit-gte25", "PROP", ("Yes", "No"), ("0.5500", "0.47")),
    _m("astatc-nhl-sj-pit-2026-12-06-saves-sj-gte28", "PROP", ("Yes", "No"), ("0.4000", "0.61")),
]


def _saves_row(team, side, line):
    return {"event_id": "g1", "sport": "nhl", "kind": "prop", "market": "team_total_saves", "team": team,
            "player_name": None, "side": side, "line": line, "segment": "full",
            "home_team": "Pittsburgh Penguins", "away_team": "San Jose Sharks", "selected_date": None,
            "commence_time": "2026-12-07T00:00:00Z"}


def _saves_join(rows, monkeypatch):
    monkeypatch.setenv(pm.PROP_LEAGUES_ENV, "nhl")
    return pm.join_polymarket_to_board(_SAVES_MARKETS, rows, selected_date=DATE)


def test_club_saves_off_never_matches(monkeypatch):
    monkeypatch.delenv(pm.NHL_CLUB_SAVES_ENV, raising=False)
    rep = _saves_join([_saves_row("Pittsburgh Penguins", "over", 24.5)], monkeypatch)
    assert rep["matched"] == 0


def test_club_saves_on_pairs_each_club_with_its_own_contract(monkeypatch):
    monkeypatch.setenv(pm.NHL_CLUB_SAVES_ENV, "on")
    rows = [_saves_row("Pittsburgh Penguins", "over", 24.5), _saves_row("Pittsburgh Penguins", "under", 24.5),
            _saves_row("San Jose Sharks", "over", 27.5), _saves_row("San Jose Sharks", "over", 24.5)]
    rep = _saves_join(rows, monkeypatch)
    by = {(m["side"], m["line"], m["polymarket_slug"]) for m in rep["matches"]}
    assert ("over", 24.5, "astatc-nhl-sj-pit-2026-12-06-saves-pit-gte25") in by
    assert ("under", 24.5, "astatc-nhl-sj-pit-2026-12-06-saves-pit-gte25") in by
    assert ("over", 27.5, "astatc-nhl-sj-pit-2026-12-06-saves-sj-gte28") in by
    # San Jose at 24.5 must not take Pittsburgh's 25+ contract.
    assert rep["matched"] == 3
    prob = {(m["side"], m["line"]): m["polymarket_probability"] for m in rep["matches"]}
    assert prob[("over", 24.5)] == pytest.approx(0.55) and prob[("under", 24.5)] == pytest.approx(0.47)


def test_club_saves_a_team_outside_the_fixture_or_a_foreign_club_token_refuses(monkeypatch):
    monkeypatch.setenv(pm.NHL_CLUB_SAVES_ENV, "on")
    rep = _saves_join([_saves_row("Boston Bruins", "over", 24.5)], monkeypatch)
    assert rep["matched"] == 0 and rep["refusals"].get("club_saves_team_not_in_fixture") == 1
    assert pm._parse_player_prop(pm.parse_slug("astatc-nhl-sj-pit-2026-12-06-saves-bos-gte25"),
                                 frozenset({"nhl"})) is None


# --- Polymarket player token variants (football PR 184: `cstr` for C.J. Stroud, `lukesch` for Luke Schoonmaker) --

_NFL_MARKETS = [
    _m("astatc-nfl-hou-ten-2026-12-06-pyd-cstr-gte250", "PROP", ("Yes", "No"), ("0.5200", "0.49")),
    _m("astatc-nfl-hou-ten-2026-12-06-recyd-lukesch-gte25", "PROP", ("Yes", "No"), ("0.4000", "0.61")),
]


def _nfl_row(player, market, line, side="over"):
    return {"event_id": "f1", "sport": "nfl", "kind": "prop", "market": market, "player_name": player, "line": line,
            "side": side, "segment": "full", "home_team": "Tennessee Titans", "away_team": "Houston Texans",
            "selected_date": None, "commence_time": "2026-12-07T18:00:00Z"}


def test_token_variants_follow_the_venue_forms():
    assert pm._polymarket_token_variants("C.J. Stroud") == ["cstr"]
    assert "lukesch" in pm._polymarket_token_variants("Luke Schoonmaker")
    assert pm._polymarket_token_variants("Ty France") == []


def test_variants_off_match_nothing_and_on_match_unique_rows(monkeypatch):
    monkeypatch.setenv(pm.PROP_LEAGUES_ENV, "nfl")
    rows = [_nfl_row("C.J. Stroud", "player_pass_yds", 249.5), _nfl_row("Luke Schoonmaker", "player_reception_yds", 24.5)]
    monkeypatch.delenv(pm.PROP_TOKEN_VARIANTS_ENV, raising=False)
    off = pm.join_polymarket_to_board(_NFL_MARKETS, rows, selected_date=DATE)
    monkeypatch.setenv(pm.PROP_TOKEN_VARIANTS_ENV, "on")
    on = pm.join_polymarket_to_board(_NFL_MARKETS, rows, selected_date=DATE)
    assert off["matched"] == 0 and off["prop_variant_token_matches"] == 0
    assert {m["polymarket_slug"] for m in on["matches"]} == {m["slug"] for m in _NFL_MARKETS}
    assert on["prop_variant_token_matches"] == 2


def test_a_variant_another_board_player_derives_refuses(monkeypatch):
    monkeypatch.setenv(pm.PROP_LEAGUES_ENV, "nfl")
    monkeypatch.setenv(pm.PROP_TOKEN_VARIANTS_ENV, "on")
    # `C. Strand` derives plain `cstr`, the variant C.J. Stroud would take, so it is not unique to him.
    rows = [_nfl_row("C.J. Stroud", "player_pass_yds", 249.5), _nfl_row("C. Strand", "player_pass_yds", 249.5)]
    rep = pm.join_polymarket_to_board(_NFL_MARKETS, rows, selected_date=DATE)
    assert rep["prop_variant_token_matches"] == 0


def test_the_plain_token_listed_means_no_variant_is_tried(monkeypatch):
    monkeypatch.setenv(pm.PROP_LEAGUES_ENV, "nfl")
    monkeypatch.setenv(pm.PROP_TOKEN_VARIANTS_ENV, "on")
    markets = _NFL_MARKETS + [_m("astatc-nfl-hou-ten-2026-12-06-recyd-luksch-gte40", "PROP", ("Yes", "No"),
                                 ("0.3000", "0.71"))]
    rep = pm.join_polymarket_to_board(markets, [_nfl_row("Luke Schoonmaker", "player_reception_yds", 24.5)],
                                      selected_date=DATE)
    assert rep["matched"] == 0 and rep["prop_variant_token_matches"] == 0


# --- one bad prop rung, not the whole ladder (football MNF lead) ----------------------------------------------------

def _ladder_markets(prices):
    return [_m(f"astatc-nfl-hou-ten-2026-12-06-recyd-cookup-gte{n}", "PROP", ("Yes", "No"),
               (f"{p:.4f}", f"{1 - p + 0.02:.4f}")) for n, p in prices]


def _ladder_rows(lines):
    return [_nfl_row("Cooper Kupp", "player_reception_yds", line) for line in lines]


def test_rung_drop_off_condemns_the_ladder_and_on_drops_only_the_bad_rung(monkeypatch):
    monkeypatch.setenv(pm.PROP_LEAGUES_ENV, "nfl")
    markets = _ladder_markets([(40, 0.70), (50, 0.55), (60, 0.62), (70, 0.30), (80, 0.18)])  # 60+ is out of order
    rows = _ladder_rows([39.5, 49.5, 59.5, 69.5, 79.5])
    monkeypatch.delenv(pm.PROP_RUNG_DROP_ENV, raising=False)
    off = pm.join_polymarket_to_board(markets, rows, selected_date=DATE)
    monkeypatch.setenv(pm.PROP_RUNG_DROP_ENV, "on")
    on = pm.join_polymarket_to_board(markets, rows, selected_date=DATE)
    assert off["matched"] == 0 and off["refusals"]["ladder_not_monotonic"] == 5
    assert sorted(m["line"] for m in on["matches"]) == [39.5, 49.5, 69.5, 79.5]
    assert on["ladder_rungs_dropped"] == 1


def test_rung_drop_still_condemns_a_ladder_that_would_lose_more_than_a_third(monkeypatch):
    monkeypatch.setenv(pm.PROP_LEAGUES_ENV, "nfl")
    monkeypatch.setenv(pm.PROP_RUNG_DROP_ENV, "on")
    markets = _ladder_markets([(40, 0.30), (50, 0.55), (60, 0.70)])  # rising everywhere: no small fix
    rep = pm.join_polymarket_to_board(markets, _ladder_rows([39.5, 49.5, 59.5]), selected_date=DATE)
    assert rep["matched"] == 0 and rep["ladder_rungs_dropped"] == 0


def test_monotonic_keep_is_the_largest_ordered_subset():
    ordered = [(1.5, 0.8, 0), (2.5, 0.6, 1), (3.5, 0.65, 2), (4.5, 0.4, 3)]
    assert pm._monotonic_rung_keep(ordered, "over") == {0, 1, 3}
    assert pm._monotonic_rung_keep([(1.5, 0.4, 0), (2.5, 0.6, 1)], "over") is None
