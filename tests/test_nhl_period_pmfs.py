"""hockeysim per-period distributions (lane `nhl-period-lines`): off by default, additive, coherent."""
from __future__ import annotations

import json

import pytest

from syndicate.features.nhl.sim_engine.hockeysim.game_market_sim import SimConfig, simulate_from_period_lambdas

HP = [1.05, 1.15, 1.2]
AP = [0.9, 1.0, 1.05]


def _cfg(**kw):
    base = dict(n_sims=20000, random_state=7, tie_weight=0.3, full_game_settlement=True,
                ot_home_win_prob=0.52, emit_pmfs=True, empty_net_p=0.2)
    base.update(kw)
    return SimConfig(**base)


def _run(**kw):
    return simulate_from_period_lambdas(HP, AP, total_line=6.5, puck_line=-1.5, cfg=_cfg(**kw))


def test_off_is_absent_and_on_changes_no_other_key():
    off = _run()
    on = _run(emit_period_pmfs=True)
    assert "period_pmfs" not in off
    assert "period_pmfs" in on  # reachability: off != on
    assert {k: v for k, v in on.items() if k != "period_pmfs"} == off


def test_each_period_pmf_is_a_distribution_and_matches_its_lambda():
    pmfs = _run(emit_period_pmfs=True)["period_pmfs"]
    assert sorted(pmfs) == ["p1", "p2", "p3"]
    for seg, parts in pmfs.items():
        for kind in ("total", "margin"):
            assert sum(parts[kind].values()) == pytest.approx(1.0, abs=1e-9), (seg, kind)
    # P1 / P2 carry no empty-net goal, and tie weighting only nudges them: the mean sits near h + a.
    for i, seg in enumerate(("p1", "p2")):
        mean = sum(k * v for k, v in pmfs[seg]["total"].items())
        assert mean == pytest.approx(HP[i] + AP[i], abs=0.06)
        margin_mean = sum(k * v for k, v in pmfs[seg]["margin"].items())
        assert margin_mean == pytest.approx(HP[i] - AP[i], abs=0.06)


def test_periods_add_up_to_the_regulation_game_including_empty_net():
    out = _run(emit_period_pmfs=True)
    pmfs = out["period_pmfs"]
    period_sum = sum(sum(k * v for k, v in pmfs[s]["total"].items()) for s in ("p1", "p2", "p3"))
    settled_mean = sum(k * v for k, v in out["settled_total_pmf"].items())
    # settled = regulation (with empty-net goals, all in P3) + one goal per regulation tie
    assert period_sum + out["p_reg_tie"] == pytest.approx(settled_mean, abs=1e-9)
    p3_no_en = sum(k * v for k, v in _run(emit_period_pmfs=True, empty_net_p=None)["period_pmfs"]["p3"]["total"].items())
    p3_en = sum(k * v for k, v in pmfs["p3"]["total"].items())
    assert p3_en > p3_no_en


def test_adapter_and_artifact_follow_the_env_switch(monkeypatch):
    from syndicate.features.nhl.sim_engine.hockeysim import adapters
    from syndicate.features.nhl.sim_engine.hockeysim.artifacts import prediction_to_row
    from syndicate.features.nhl.sim_engine.hockeysim.contracts import (
        HockeyGameFeatures, HockeyMarketLines, HockeyTeamFeatures,
    )

    game = HockeyGameFeatures(
        date="2026-12-04", game_pk="1",
        home=HockeyTeamFeatures(name="Boston Bruins", period_goal_lambdas=HP),
        away=HockeyTeamFeatures(name="Toronto Maple Leafs", period_goal_lambdas=AP),
        market=HockeyMarketLines(total_line=6.5),
    )
    monkeypatch.delenv(adapters.ENV_PERIOD_PMFS, raising=False)
    off = adapters.build_game_prediction(game, n_sims=4000, seed=3)
    monkeypatch.setenv(adapters.ENV_PERIOD_PMFS, "1")
    on = adapters.build_game_prediction(game, n_sims=4000, seed=3)
    assert off.period_pmfs is None
    assert on.period_pmfs is not None and sorted(on.period_pmfs) == ["p1", "p2", "p3"]
    assert prediction_to_row(off)["period_pmfs"] == ""
    parsed = json.loads(prediction_to_row(on)["period_pmfs"])
    assert sorted(parsed["p2"]) == ["margin", "total"]
    # every other published number is unchanged by the switch
    row_off, row_on = prediction_to_row(off), prediction_to_row(on)
    assert {k: v for k, v in row_on.items() if k != "period_pmfs"} == {k: v for k, v in row_off.items() if k != "period_pmfs"}


# ---- team goal pmfs (lane nhl-period-lines, 2026-12-06): each club's settled goals + regulation three-way


def test_team_goal_pmfs_off_is_absent_and_on_changes_no_other_key():
    off = _run()
    on = _run(emit_team_pmfs=True)
    assert "team_goal_pmfs" not in off and "team_goal_pmfs" in on
    assert {k: v for k, v in on.items() if k != "team_goal_pmfs"} == off


def test_team_goal_pmfs_are_coherent_with_the_served_run():
    out = _run(emit_team_pmfs=True)
    t = out["team_goal_pmfs"]
    for side in ("home", "away"):
        assert sum(t[side].values()) == pytest.approx(1.0, abs=1e-9)
    mean_h = sum(k * v for k, v in t["home"].items())
    mean_a = sum(k * v for k, v in t["away"].items())
    assert mean_h == pytest.approx(out["expected_home_goals"], abs=1e-9)
    assert mean_a == pytest.approx(out["expected_away_goals"], abs=1e-9)
    settled_mean = sum(k * v for k, v in out["settled_total_pmf"].items())
    assert mean_h + mean_a == pytest.approx(settled_mean, abs=1e-9)
    assert t["reg"] == {"home": out["p_reg_home"], "tie": out["p_reg_tie"], "away": out["p_reg_away"]}
    assert sum(t["reg"].values()) == pytest.approx(1.0, abs=1e-9)


def test_team_goal_pmfs_follow_the_env_switch_into_the_artifact(monkeypatch):
    from syndicate.features.nhl.sim_engine.hockeysim import adapters, artifacts

    monkeypatch.delenv(adapters.ENV_TEAM_GOAL_PMFS, raising=False)
    assert adapters.team_goal_pmfs_enabled() is False
    monkeypatch.setenv(adapters.ENV_TEAM_GOAL_PMFS, "on")
    assert adapters.team_goal_pmfs_enabled() is True
    assert artifacts.PREDICTIONS_COLUMNS[-1] == "team_goal_pmfs"
    js = artifacts._team_goal_pmfs_json({"home": {2: 0.6, 3: 0.4}, "away": {1: 1.0}, "reg": {"home": 0.5, "tie": 0.2, "away": 0.3}})
    assert json.loads(js) == {"home": {"2": 0.6, "3": 0.4}, "away": {"1": 1.0}, "reg": {"away": 0.3, "home": 0.5, "tie": 0.2}}
    assert artifacts._team_goal_pmfs_json(None) == ""


def test_projection_index_parses_and_orients_team_goal_pmfs():
    import json as _json

    from syndicate.features.nhl.game_projections import NhlGameProjectionEntry, _parse_team_goal_pmfs

    raw = _json.dumps({"home": {"0": 0.4, "1": 0.6}, "away": {"0": 0.7, "2": 0.3},
                       "reg": {"away": 0.3, "home": 0.5, "tie": 0.2}})
    tg = _parse_team_goal_pmfs(raw)
    assert tg == {"home": {0: 0.4, 1: 0.6}, "away": {0: 0.7, 2: 0.3}, "reg": {"home": 0.5, "tie": 0.2, "away": 0.3}}
    assert _parse_team_goal_pmfs("") is None and _parse_team_goal_pmfs('{"home": {}}') is None
    e = NhlGameProjectionEntry(home="A", away="B", p_home_ml=None, model_total=None, model_spread=None,
                               p_home_pl_minus_1_5=None, p_over=None, totals_line_used=None, anchor_state="anchored",
                               team_goal_pmfs=tg)
    f = e.oriented(flipped=True).team_goal_pmfs
    assert f["home"] == tg["away"] and f["reg"] == {"home": 0.3, "tie": 0.2, "away": 0.5}
