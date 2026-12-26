"""A pregame-priced row for a game already under way is refused at plan time (default off).

The live order builders refuse on the kickoff clock; the plan did not, so a paper row could be written against a
started game whenever the row's state text said pregame. The switch is SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import portfolio_commit as pc
from syndicate.features.shared.portfolio_commit import commit_portfolio
from syndicate.features.shared.portfolio_settings import PortfolioSettings

KICKOFF = "2026-12-26T19:00:00Z"
AFTER = datetime(2026, 12, 26, 19, 40, tzinfo=timezone.utc)
BEFORE = datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_FAIR_NOISE_PP", "0")
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_MARKET_FAIR_SPORTS", "ncaaf")
    monkeypatch.delenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", raising=False)
    monkeypatch.setattr(pc, "_utcnow", lambda: AFTER)


def _settings() -> PortfolioSettings:
    return PortfolioSettings(
        bankroll_units=1000.0,
        max_slate_exposure_fraction=1.0,
        min_ev_pct=-100.0,
        max_positions=50,
        min_stake_units=0.0,
    )


def _row(**overrides):
    row = {
        "sport": "ncaaf",
        "event_id": "abc123",
        "kind": "game",
        "market": "totals",
        "segment": "full",
        "line": 48.5,
        "player_name": None,
        "home_team": "Pittsburgh Panthers",
        "away_team": "James Madison Dukes",
        "commence_time": KICKOFF,
        "side": "over",
        "quote": {"price": 105, "bookmaker": "prophetx"},
        "ev_pct": 4.7,
        "model_edge_pct": 3.2,
        "score": {"score": 4.28, "price_reliability": 1.0},
        "game_state": "scheduled",
        "is_live": False,
        "market_state": "pregame",
    }
    row.update(overrides)
    return row


def _plan(row):
    return commit_portfolio([row], selected_date="2026-12-26", settings=_settings())


def test_off_by_default_a_started_pregame_row_is_still_sized():
    assert _plan(_row())["totals"]["positions"] == 1


def test_on_a_stuck_pregame_row_after_kickoff_is_refused_by_name(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    plan = _plan(_row())
    assert plan["positions"] == []
    assert plan["refusals"] == {"game_started": 1}


def test_on_off_differs_only_by_the_switch(monkeypatch):
    # Reachability: the same row, the only difference is the env value.
    off = _plan(_row())["totals"]["positions"]
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    on = _plan(_row())["totals"]["positions"]
    assert (off, on) == (1, 0)


def test_before_kickoff_is_untouched(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    monkeypatch.setattr(pc, "_utcnow", lambda: BEFORE)
    assert _plan(_row())["totals"]["positions"] == 1


@pytest.mark.parametrize("state", ["Delayed", "Rain delay", "Delayed - Weather", "Warmup"])
def test_a_delayed_or_warmup_game_is_not_refused_on_the_clock(monkeypatch, state):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    assert _plan(_row(game_state=state))["totals"]["positions"] == 1


LIVE_PROJECTION = {"basis": "live_resim", "live_prob_over": 0.6}


def test_a_live_model_view_is_left_to_the_in_play_gates(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    row = _row(game_state="live", is_live=True, market_state="live", projection=LIVE_PROJECTION)
    assert pc._sim_view_of(row)["sim_view"].startswith("live_")
    assert "game_started" not in _plan(row)["refusals"]


def test_a_pregame_model_view_on_a_game_the_grid_reads_live_is_refused(monkeypatch):
    # The Virginia-Northwestern shape: the grid says live, the model view is the pregame one.
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    monkeypatch.setattr(pc, "_utcnow", lambda: BEFORE)  # the clock alone would not refuse it
    row = _row(game_state="live", is_live=True, market_state="live")
    assert not pc._sim_view_of(row)["sim_view"].startswith("live_")
    assert _plan(row)["refusals"] == {"game_started": 1}


def test_a_grid_live_flag_over_a_stuck_state_text_is_refused_with_a_pregame_view(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    monkeypatch.setattr(pc, "_utcnow", lambda: BEFORE)
    assert _plan(_row(game_state="scheduled", market_state="live"))["refusals"] == {"game_started": 1}


def test_a_delayed_game_the_grid_reads_live_is_still_refused(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    assert _plan(_row(game_state="Delayed", market_state="live"))["refusals"] == {"game_started": 1}


@pytest.mark.parametrize("edge", [None])
def test_a_row_with_no_model_view_is_not_this_rules_business(monkeypatch, edge):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    row = _row(model_edge_pct=edge)
    assert pc._sim_view_of(row)["sim_view"] in ("none", "unpriced")
    assert pc._refuses_started_game(row, now=AFTER) is False


def test_an_unreadable_kickoff_with_no_grid_signal_is_not_treated_as_started(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    for value in (None, "", "not a time"):
        assert _plan(_row(commence_time=value))["totals"]["positions"] == 1


@pytest.mark.parametrize("sport", ["nba", "nfl", "mlb", "nhl", "wnba", "ncaab", "soccer"])
def test_every_sport_is_covered(sport):
    assert pc._refuses_started_game(_row(sport=sport), now=AFTER) is True


@pytest.mark.parametrize("value", ["off", "no", "0", "", "enabled", "ON1"])
def test_only_an_exact_on_value_enables_it(monkeypatch, value):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", value)
    assert pc._refuse_started_game_on() is False


def test_the_paper_ladder_applies_the_same_refusal(monkeypatch):
    from syndicate.features.shared.paper_ladder import build_ladder_plan

    row = _row(suggested=True, ev_pct_net_of_fee=4.7)

    def plan():
        return build_ladder_plan([row], venue="kalshi", selected_date="2026-12-26", staked_position_keys=frozenset())

    assert "game_started" not in plan()["refusals"]
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME", "on")
    result = plan()
    assert result["refusals"].get("game_started") == 1
    assert result["positions"] == []
