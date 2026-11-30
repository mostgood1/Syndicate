"""The live stake multiplier, step 1 of the step-up plan (lane `live-stake-step-up`).

REACHABILITY FIRST (`model_engine_standard`): the flag is shown to change the
live plan (`off != on`) on the real call path, `commit_live_venue_plan`, with
compounding ON as on the fleet, before anything is asserted about the numbers.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import live_stake_band as band
from syndicate.features.shared import live_stake_multiplier as mult
from syndicate.features.shared import venue_capital as vc
from syndicate.features.shared.portfolio_settings import PortfolioSettings

_DATE = "2026-12-08"
_TICKER = "KXNBAGAME-26DEC08OKCSAS-OKC"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_REFRESH_STATE_BACKEND", "file")
    (tmp_path / "intelligence").mkdir(parents=True, exist_ok=True)
    for name in (
        mult.MULTIPLIER_ENV,
        band.MODE_ENV,
        band.SMALL_EDGE_ENV,
        vc.COMPOUNDING_MODE_ENV,
        "SYNDICATE_COMPOUNDING_MIN_STAKE",
        "SYNDICATE_COMPOUNDING_BANKROLL_FRACTION",
        "SYNDICATE_COMPOUNDING_BANKROLL_MAX_DOLLARS",
    ):
        monkeypatch.delenv(name, raising=False)
    yield


# ---- config ---------------------------------------------------------------


def test_absent_is_off():
    cfg = mult.multiplier_config()
    assert cfg == {"multiplier": 1.0, "on": False, "raw": None, "invalid": None}


@pytest.mark.parametrize("raw, value", [("2", 2.0), ("1.5", 1.5), (" 2.0 ", 2.0)])
def test_a_value_in_range_is_on(monkeypatch, raw, value):
    monkeypatch.setenv(mult.MULTIPLIER_ENV, raw)
    cfg = mult.multiplier_config()
    assert cfg["on"] is True and cfg["multiplier"] == value


def test_one_is_off(monkeypatch):
    monkeypatch.setenv(mult.MULTIPLIER_ENV, "1")
    assert mult.multiplier_config()["on"] is False


@pytest.mark.parametrize(
    "raw, reason",
    [
        ("two", mult.INVALID_UNPARSEABLE),
        ("nan", mult.INVALID_UNPARSEABLE),
        ("inf", mult.INVALID_UNPARSEABLE),
        ("0.5", mult.INVALID_BELOW_ONE),
        ("-2", mult.INVALID_BELOW_ONE),
        ("20", mult.INVALID_ABOVE_CEILING),
        ("2.01", mult.INVALID_ABOVE_CEILING),
    ],
)
def test_an_unusable_value_is_off_never_guessed(monkeypatch, raw, reason):
    monkeypatch.setenv(mult.MULTIPLIER_ENV, raw)
    cfg = mult.multiplier_config()
    assert cfg["on"] is False and cfg["multiplier"] == 1.0 and cfg["invalid"] == reason


def test_the_ceiling_is_step_one():
    assert mult.HARD_CEILING == 2.0


# ---- on the real call path, compounding ON as on the fleet ----------------


def _settings(**overrides) -> PortfolioSettings:
    values = dict(
        bankroll_units=1000.0, max_slate_exposure_fraction=1.0, min_ev_pct=-100.0,
        max_positions=50, min_stake_units=1.0,
    )
    values.update(overrides)
    return PortfolioSettings(**values)


def _row(event_id, *, score=5.0):
    return {
        "sport": "nba", "event_id": event_id, "kind": "game", "market": "h2h",
        "segment": "full_game", "line": None, "player_name": None,
        "home_team": "Home", "away_team": "Away", "commence_time": "2026-12-09T01:00:00Z",
        "side": "home", "quote": {"price": -110, "bookmaker": "kalshi"},
        "ev_pct": 4.5, "model_edge_pct": 3.2,
        "score": {"score": score, "price_reliability": 0.82},
        "venue": "kalshi", "price_source": "venue_feed", "venue_ticker": _TICKER,
    }


def _resolver(bankroll, shard_cash):
    return lambda position: {"known": True, "bankroll": bankroll, "capital": bankroll, "shard": 0, "shard_cash": shard_cash}


def _plan(monkeypatch, *, bankroll=358.2, shard_cash=228.29):
    from pipeline.portfolio_commit import commit_live_venue_plan

    monkeypatch.setenv(vc.COMPOUNDING_MODE_ENV, "on")
    return commit_live_venue_plan(
        [_row("g1"), _row("g2", score=4.0)],
        selected_date=_DATE,
        settings=_settings(),
        venue="kalshi",
        bankroll_resolver=_resolver(bankroll, shard_cash),
    )


def test_multiplier_reaches_the_live_plan_off_differs_from_on(monkeypatch):
    off = _plan(monkeypatch)
    assert off["positions"], "fixture must commit positions or this proves nothing"
    assert all(p["stake_dollars"] > 0 for p in off["positions"])
    monkeypatch.setenv(mult.MULTIPLIER_ENV, "2")
    on = _plan(monkeypatch)
    off_stakes = {p["position_key"]: p["stake_dollars"] for p in off["positions"]}
    on_stakes = {p["position_key"]: p["stake_dollars"] for p in on["positions"]}
    # The same bets, at twice the size.
    assert set(on_stakes) == set(off_stakes)
    for key, stake in off_stakes.items():
        assert on_stakes[key] == pytest.approx(round(stake * 2, 2), abs=0.011)
    assert on["refusals"] == off["refusals"]
    assert sum(on["refusals"].values()) + len(on["positions"]) == on["rows_in"]
    assert on["totals"]["staked_dollars"] == pytest.approx(sum(on_stakes.values()), abs=0.01)
    stamp = on["stake_multiplier"]
    assert stamp["on"] is True and stamp["multiplier"] == 2.0
    assert stamp["multiplied"] == len(on_stakes)


def test_off_leaves_the_plan_exactly_as_today(monkeypatch):
    baseline = _plan(monkeypatch)
    monkeypatch.setenv(mult.MULTIPLIER_ENV, "1")
    one = _plan(monkeypatch)
    assert "stake_multiplier" not in baseline and "stake_multiplier" not in one
    assert [p["stake_dollars"] for p in one["positions"]] == [p["stake_dollars"] for p in baseline["positions"]]


def test_an_invalid_value_is_recorded_and_changes_nothing(monkeypatch):
    baseline = _plan(monkeypatch)
    monkeypatch.setenv(mult.MULTIPLIER_ENV, "20")
    plan = _plan(monkeypatch)
    assert plan["stake_multiplier"] == {"on": False, "raw": "20", "invalid": mult.INVALID_ABOVE_CEILING}
    assert [p["stake_dollars"] for p in plan["positions"]] == [p["stake_dollars"] for p in baseline["positions"]]


def test_paper_sizing_is_untouched(monkeypatch):
    """`commit_portfolio` (paper2's and the main plan's sizer) never sees the multiplier."""
    from syndicate.features.shared.portfolio_commit import commit_portfolio

    before = commit_portfolio([_row("g1"), _row("g2", score=4.0)], selected_date=_DATE, settings=_settings())
    monkeypatch.setenv(mult.MULTIPLIER_ENV, "2")
    after = commit_portfolio([_row("g1"), _row("g2", score=4.0)], selected_date=_DATE, settings=_settings())
    assert [p["stake_dollars"] for p in after["positions"]] == [p["stake_dollars"] for p in before["positions"]]
    assert "stake_multiplier" not in after


# ---- funding ---------------------------------------------------------------


def _position(stake, shard_cash):
    return {
        "position_key": f"k{stake}",
        "stake_dollars": stake,
        "compounding": {"known": True, "shard_cash": shard_cash, "capital": 358.2},
        "attribution": {"stake_dollars_ev_only": stake / 2, "stake_dollars_sim_delta": stake / 2},
    }


def test_a_stake_is_never_multiplied_past_its_funding_cash(monkeypatch):
    monkeypatch.setenv(mult.MULTIPLIER_ENV, "2")
    plan = {"positions": [_position(3.0, 100.0), _position(3.0, 4.5), _position(3.0, 2.0)]}
    mult.apply_live_stake_multiplier(plan, venue="kalshi")
    full, trimmed, unfunded = plan["positions"]
    assert full["stake_dollars"] == 6.0
    assert full["attribution"] == {"stake_dollars_ev_only": 3.0, "stake_dollars_sim_delta": 3.0}
    assert trimmed["stake_dollars"] == 4.5 and trimmed["stake_multiplier"]["trimmed_to_funding"] is True
    # Cash under the original stake: left as it was, for the executor's own checks.
    assert unfunded["stake_dollars"] == 3.0 and unfunded["stake_multiplier"]["left_unfunded"] is True
    stamp = plan["stake_multiplier"]
    assert (stamp["multiplied"], stamp["trimmed_to_funding"], stamp["left_unfunded"]) == (2, 1, 1)
    assert stamp["staked_dollars_after"] == pytest.approx(13.5)


def test_no_funding_stamp_multiplies_and_leaves_the_bound_to_the_executor(monkeypatch):
    monkeypatch.setenv(mult.MULTIPLIER_ENV, "1.5")
    plan = {"positions": [{"position_key": "a", "stake_dollars": 0.58}]}
    mult.apply_live_stake_multiplier(plan, venue="kalshi")
    assert plan["positions"][0]["stake_dollars"] == 0.87
