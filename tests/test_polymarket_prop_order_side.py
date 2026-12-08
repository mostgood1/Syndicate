"""Polymarket `gte<N>` player props resolve to an order side, by the slug's grammar.

MEASURED 2026-09-22 15:57:22Z on live-odds-worker, the first Polymarket pass after
`commence_time` stopped masking it:

    POLYMARKET_SIDE_REFUSED slug=astatc-mlb-az-col-2026-09-22-k-micsor-gte5
      market='strikeouts' side='over' reason=yes_no_market_subject_is_not_our_side
      outcomes=['Yes', 'No']

`_polymarket_resolve_market` had branches for totals, spreads and team markets and
NONE for player props. A prop fell into the team matcher (a player is not in
`['Yes','No']`) and then into the soccer subject rule (is the slug's subject our
TEAM?), so every Polymarket player prop refused.

"At least N" is the board's OVER of N-0.5 by the slug's own construction -- the
board join prices it that way (`_prop_probability_for_side`) -- so over buys `Yes`
and under buys `No`. A count has no draw leg, so `No` is exactly the under.
"""
from __future__ import annotations

from syndicate.features.shared.polymarket_us_orders import order_body
from tests.test_execute_portfolio import _artifact_env

SLUG = "astatc-mlb-az-col-2026-09-22-k-micsor-gte5"


def _row(outcomes=("Yes", "No"), prices=("0.52", "0.48"), slug=SLUG, **extra):
    row = {"slug": slug, "outcomes": list(outcomes), "outcomePrices": list(prices),
           "orderPriceMinTickSize": "0.01", "minimumTradeQty": "1", "orderable": True}
    row.update(extra)
    return row


class _PropReq:
    venue_ticker = SLUG
    sport = "mlb"
    market = "strikeouts"
    player_name = "Michael Soroka"
    line = 4.5
    side = "over"
    home_team = "Colorado Rockies"
    away_team = "Arizona Diamondbacks"
    requested_price = 0.52
    requested_stake_dollars = 5.0
    position_key = "pk-soroka-k"
    selected_date = "2026-09-22"
    venue = "polymarket"
    event_id = "afbac30624ec"
    book = None
    segment = None
    commence_time = "2026-09-23T00:40:00Z"


def _resolve(monkeypatch, request=None, **row_kw):
    monkeypatch.setenv("SYNDICATE_POLYMARKET_CROSS_TICKS", "0")
    runner = _artifact_env(monkeypatch, markets=[_row(**row_kw)])
    return runner._polymarket_resolve_market(request or _PropReq())


def _body_for(request, resolved):
    slug, price, tick, min_qty, outcome_index, (yes_leg_index, yes_leg_reason) = resolved
    return order_body(request, market_slug=slug, price_dollars=price, tick_size=tick,
                      minimum_trade_qty=min_qty, outcome_index=outcome_index,
                      yes_leg_index=yes_leg_index, yes_leg_reason=yes_leg_reason)


# ------------------------------------------------------------------ the fix
def test_over_resolves_to_the_yes_outcome_and_a_yes_order(monkeypatch, capsys):
    resolved = _resolve(monkeypatch)
    assert resolved is not None, "the production refusal still fires -- the fix is inert"
    assert resolved[4] == 0 and resolved[5] == (0, "gte_prop_yes_by_name")
    assert abs(resolved[1] - 0.52) < 1e-9, "priced off the Yes outcome"
    body = _body_for(_PropReq(), resolved)
    assert body["outcomeSide"] == "OUTCOME_SIDE_YES"
    assert body["price"]["value"] == "0.52"
    assert "yes_no_market_subject_is_not_our_side" not in capsys.readouterr().out


def test_under_resolves_to_the_no_outcome_and_a_no_order(monkeypatch):
    class _Under(_PropReq):
        side = "under"
        requested_price = 0.48
    resolved = _resolve(monkeypatch, _Under())
    assert resolved is not None
    assert resolved[4] == 1, "No sits at index 1"
    assert abs(resolved[1] - 0.48) < 1e-9, "priced off the No outcome, not Yes"
    body = _body_for(_Under(), resolved)
    assert body["outcomeSide"] == "OUTCOME_SIDE_NO"
    # A NO order is sent at the YES price (1 - 0.48), the venue's convention.
    assert body["price"]["value"] == "0.52"


def test_the_yes_leg_is_found_by_name_when_the_array_is_reversed(monkeypatch):
    resolved = _resolve(monkeypatch, outcomes=("No", "Yes"), prices=("0.48", "0.52"))
    assert resolved is not None
    assert resolved[4] == 1 and resolved[5][0] == 1
    assert abs(resolved[1] - 0.52) < 1e-9


def test_a_batter_prop_resolves_too(monkeypatch):
    class _Hits(_PropReq):
        venue_ticker = "astatc-mlb-sd-cin-2026-09-22-hits-jacmer-gte2"
        market = "batter_hits"
        player_name = "Jackson Merrill"
        line = 1.5
    resolved = _resolve(monkeypatch, _Hits(), slug="astatc-mlb-sd-cin-2026-09-22-hits-jacmer-gte2")
    assert resolved is not None and resolved[4] == 0


def test_a_venue_yes_leg_that_agrees_is_accepted(monkeypatch):
    assert _resolve(monkeypatch, yesLegIndex=0) is not None


# ------------------------------------------------------------ the refusals
def test_a_venue_yes_leg_that_DISAGREES_refuses(monkeypatch, capsys):
    """The venue says the long token is the `No` outcome: buying YES would buy
    the other side. Refused, never guessed."""
    assert _resolve(monkeypatch, yesLegIndex=1) is None
    assert "prop_yes_leg_disagrees_with_venue" in capsys.readouterr().out


def test_a_slug_for_another_line_refuses(monkeypatch, capsys):
    class _Line(_PropReq):
        line = 5.5  # gte5 is over 4.5, not 5.5
    assert _resolve(monkeypatch, _Line()) is None
    assert "prop_slug_line_disagrees" in capsys.readouterr().out


def test_a_slug_for_another_player_refuses(monkeypatch, capsys):
    class _Other(_PropReq):
        player_name = "Payton Tolle"
    assert _resolve(monkeypatch, _Other()) is None
    assert "prop_slug_player_disagrees" in capsys.readouterr().out


def test_a_slug_for_another_market_refuses(monkeypatch, capsys):
    class _Market(_PropReq):
        market = "outs"
    assert _resolve(monkeypatch, _Market()) is None
    assert "prop_slug_market_disagrees" in capsys.readouterr().out


def test_outcomes_that_are_not_yes_no_refuse(monkeypatch, capsys):
    assert _resolve(monkeypatch, outcomes=("Over", "Under")) is None
    assert "prop_outcomes_not_yes_no" in capsys.readouterr().out


def test_a_team_side_on_a_prop_slug_refuses(monkeypatch, capsys):
    class _Home(_PropReq):
        side = "home"
    assert _resolve(monkeypatch, _Home()) is None
    assert "prop_side_not_over_under" in capsys.readouterr().out


def test_game_line_markets_never_take_the_prop_branch():
    import pipeline.execute_portfolio as runner
    assert runner._polymarket_gte_prop("tsc-mlb-cws-kc-2026-09-22-8pt5", "totals") is None
    assert runner._polymarket_gte_prop(SLUG, "strikeouts") == {
        "market": "strikeouts", "token": "micsor", "line": 4.5,
    }


# ------------------------------------------------- NBA / NHL props on the order path  [2026-12-05]
NBA_SLUG = "astatc-nba-sa-dal-2026-12-04-3pm-julcha-gte2"


class _NbaReq(_PropReq):
    """Tonight's refused position, verbatim from live-odds-worker 12-05 00:21:50Z."""
    venue_ticker = NBA_SLUG
    sport = "nba"
    market = "player_threes"
    player_name = "Julian Champagnie"
    line = 1.5
    home_team = "Dallas Mavericks"
    away_team = "San Antonio Spurs"
    position_key = "pk-champagnie-3pm"
    selected_date = "2026-12-04"
    commence_time = "2026-12-05T01:30:00Z"


def test_an_nba_prop_resolves_on_a_role_without_the_join_env(monkeypatch, capsys):
    """live-odds-worker carries no SYNDICATE_POLYMARKET_PROP_LEAGUES; the executor must still read the slug."""
    monkeypatch.delenv("SYNDICATE_POLYMARKET_PROP_LEAGUES", raising=False)
    resolved = _resolve(monkeypatch, request=_NbaReq(), slug=NBA_SLUG)
    out = capsys.readouterr().out
    assert "yes_no_total_states_no_direction" not in out, out
    assert resolved is not None, out
    assert resolved[0] == NBA_SLUG and resolved[4] == 0 and resolved[5] == (0, "gte_prop_yes_by_name")
    assert _body_for(_NbaReq(), resolved)["outcomeSide"] == "OUTCOME_SIDE_YES"


def test_an_nba_under_buys_no(monkeypatch):
    class _Under(_NbaReq):
        side = "under"
    monkeypatch.delenv("SYNDICATE_POLYMARKET_PROP_LEAGUES", raising=False)
    resolved = _resolve(monkeypatch, request=_Under(), slug=NBA_SLUG)
    assert resolved is not None and resolved[4] == 1
    assert _body_for(_Under(), resolved)["outcomeSide"] == "OUTCOME_SIDE_NO"


def test_an_nhl_goals_prop_resolves(monkeypatch):
    class _Nhl(_NbaReq):
        venue_ticker = "astatc-nhl-sj-nyi-2026-12-04-goals-maccel-gte1"
        sport = "nhl"
        market = "player_goals"
        player_name = "Macklin Celebrini"
        line = 0.5
    resolved = _resolve(monkeypatch, request=_Nhl(), slug=_Nhl.venue_ticker)
    assert resolved is not None and resolved[4] == 0


def test_an_nba_slug_for_another_rung_or_player_still_refuses(monkeypatch, capsys):
    class _Rung(_NbaReq):
        line = 2.5
    assert _resolve(monkeypatch, request=_Rung(), slug=NBA_SLUG) is None
    assert "prop_slug_line_disagrees" in capsys.readouterr().out

    class _Other(_NbaReq):
        player_name = "Devin Vassell"
    assert _resolve(monkeypatch, request=_Other(), slug=NBA_SLUG) is None
    assert "prop_slug_player_disagrees" in capsys.readouterr().out


# ------------------------------------------------- NFL anytime TD: a line-less YES/NO prop row
TD_SLUG = "astatc-nfl-was-ten-2026-12-06-td-tonpol-gte1"


class _TdReq(_PropReq):
    venue_ticker = TD_SLUG
    sport = "nfl"
    market = "player_anytime_td"
    player_name = "Tony Pollard"
    line = None
    side = "yes"
    home_team = "Tennessee Titans"
    away_team = "Washington Commanders"
    selected_date = "2026-12-06"


def test_anytime_td_yes_buys_yes_and_no_buys_no(monkeypatch):
    resolved = _resolve(monkeypatch, request=_TdReq(), slug=TD_SLUG)
    assert resolved is not None and resolved[4] == 0 and abs(resolved[1] - 0.52) < 1e-9

    class _No(_TdReq):
        side = "no"

    resolved = _resolve(monkeypatch, request=_No(), slug=TD_SLUG)
    assert resolved is not None and resolved[4] == 1 and abs(resolved[1] - 0.48) < 1e-9


def test_anytime_td_never_buys_a_two_plus_td_contract(monkeypatch):
    slug = "astatc-nfl-was-ten-2026-12-06-td-tonpol-gte2"

    class _Two(_TdReq):
        venue_ticker = slug

    assert _resolve(monkeypatch, request=_Two(), slug=slug) is None


def test_label_market_rows_refuse_when_canonical_switch_absent(monkeypatch):
    monkeypatch.delenv("SYNDICATE_POLYMARKET_PROP_CANONICAL_MARKET", raising=False)

    class _Label(_TdReq):
        market = "Anytime TD"

    assert _resolve(monkeypatch, request=_Label(), slug=TD_SLUG) is None


def test_label_market_rows_agree_with_the_canonical_slug(monkeypatch):
    """`Anytime TD` (NFL) and `ASSISTS` (NHL) are board LABELS; the slug decodes canonical."""
    monkeypatch.setenv("SYNDICATE_POLYMARKET_PROP_CANONICAL_MARKET", "on")

    class _Label(_TdReq):
        market = "Anytime TD"

    assert _resolve(monkeypatch, request=_Label(), slug=TD_SLUG) is not None
    nhl = "astatc-nhl-was-cgy-2026-12-05-ast-matcor-gte1"

    class _Nhl(_PropReq):
        venue_ticker = nhl
        sport = "nhl"
        market = "ASSISTS"
        player_name = "Matt Coronato"
        line = 0.5
        home_team = "Calgary Flames"
        away_team = "Washington Capitals"
        selected_date = "2026-12-05"

    assert _resolve(monkeypatch, request=_Nhl(), slug=nhl) is not None
