"""SYNDICATE_NHL_PERIOD_LEVEL (lane nhl-period-lines, 2026-12-11): per-period multipliers on the PERIOD pmfs only.

Reachability first: off != on on the same seed; then every full-game number is unchanged by the switch.
"""
from __future__ import annotations

from syndicate.features.nhl.sim_engine.hockeysim import adapters
from syndicate.features.nhl.sim_engine.hockeysim.artifacts import prediction_to_row
from syndicate.features.nhl.sim_engine.hockeysim.contracts import (
    HockeyGameFeatures, HockeyMarketLines, HockeyTeamFeatures,
)

HP, AP = (0.95, 1.10, 1.15), (0.85, 1.00, 1.05)


def _game():
    return HockeyGameFeatures(
        date="2026-12-11", game_pk="9",
        home=HockeyTeamFeatures(name="Boston Bruins", period_goal_lambdas=HP),
        away=HockeyTeamFeatures(name="Toronto Maple Leafs", period_goal_lambdas=AP),
        market=HockeyMarketLines(total_line=6.5),
    )


def _mean(pmf):
    return sum(k * v for k, v in pmf.items()) / sum(pmf.values())


def test_parse_rejects_absent_malformed_and_out_of_range(monkeypatch):
    for raw in (None, "", "1.06,1.05", "a,b,c", "1.06,1.05,9"):
        if raw is None:
            monkeypatch.delenv(adapters.ENV_PERIOD_LEVEL, raising=False)
        else:
            monkeypatch.setenv(adapters.ENV_PERIOD_LEVEL, raw)
        assert adapters.period_level_factors() is None
    monkeypatch.setenv(adapters.ENV_PERIOD_LEVEL, "1.060,1.050,1.000")
    assert adapters.period_level_factors() == (1.06, 1.05, 1.0)


def test_off_vs_on_moves_only_period_pmfs(monkeypatch):
    monkeypatch.setenv(adapters.ENV_PERIOD_PMFS, "1")
    monkeypatch.delenv(adapters.ENV_PERIOD_LEVEL, raising=False)
    off = adapters.build_game_prediction(_game(), n_sims=6000, seed=5)
    monkeypatch.setenv(adapters.ENV_PERIOD_LEVEL, "1.20,1.20,1.00")
    on = adapters.build_game_prediction(_game(), n_sims=6000, seed=5)
    # reachable: P1/P2 means rise by ~20 %
    for p in ("p1", "p2"):
        assert _mean(on.period_pmfs[p]["total"]) > _mean(off.period_pmfs[p]["total"]) * 1.12
    # every full-game number is untouched
    row_off, row_on = prediction_to_row(off), prediction_to_row(on)
    assert {k: v for k, v in row_on.items() if k != "period_pmfs"} == {k: v for k, v in row_off.items() if k != "period_pmfs"}


def test_level_without_period_pmfs_is_inert(monkeypatch):
    monkeypatch.delenv(adapters.ENV_PERIOD_PMFS, raising=False)
    monkeypatch.delenv(adapters.ENV_PERIOD_LEVEL, raising=False)
    off = adapters.build_game_prediction(_game(), n_sims=4000, seed=5)
    monkeypatch.setenv(adapters.ENV_PERIOD_LEVEL, "1.20,1.20,1.00")
    on = adapters.build_game_prediction(_game(), n_sims=4000, seed=5)
    assert prediction_to_row(on) == prediction_to_row(off)
