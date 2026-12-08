"""NBA bench-only minutes re-share (basketball owner, 2026-12-08).

Pins: absent = off and byte-identical; off != on (reachability); bench players scale up, regulars never scale down;
ladders move with the means; WNBA untouched; k comes from the fitted map and is bounded."""
from __future__ import annotations

import copy

import pytest

from syndicate.features.basketball_engine.orchestrator.prop_ladders import build_exact_ladder_payload
from syndicate.features.shared import nba_sim_minutes_reshare as R

ON = {R.FLAG: "on"}


def _player(name, minutes, pts_draws):
    lad = build_exact_ladder_payload(pts_draws)
    return {"player_name": name, "min_mean": minutes, "pts_mean": sum(pts_draws) / len(pts_draws), "pts_sd": 3.0,
            "reb_mean": 2.0, "pra_mean": sum(pts_draws) / len(pts_draws) + 4.0,
            "prop_ladders": {"pts": lad}, "prop_distributions": {"pts": {"mean": lad.get("mean")}}}


def _out():
    return {"players": {"home": [_player("Bench Guy", 7.0, [2, 4, 6, 8, 3, 5]), _player("Star", 36.5, [20, 25, 30, 28])],
                        "away": [_player("Mid", 15.0, [6, 8, 10, 12])]}}


def test_absent_is_off_and_identical():
    out = _out(); before = copy.deepcopy(out)
    s = R.apply_nba_minutes_reshare(out, league_code="nba", build_ladder=build_exact_ladder_payload, env={})
    assert s["applied"] is False and out == before


def test_on_differs_from_off():
    off, on = _out(), _out()
    R.apply_nba_minutes_reshare(off, league_code="nba", build_ladder=build_exact_ladder_payload, env={})
    s = R.apply_nba_minutes_reshare(on, league_code="nba", build_ladder=build_exact_ladder_payload, env=ON)
    assert s["applied"] and s["players"] == 2 and off != on


def test_bench_up_star_untouched():
    out = _out()
    R.apply_nba_minutes_reshare(out, league_code="nba", build_ladder=build_exact_ladder_payload, env=ON)
    bench, star = out["players"]["home"]
    k = R.k_for(7.0)
    assert k == pytest.approx(13.6 / 7.0)
    assert bench["min_mean"] == pytest.approx(7.0 * k) and bench["pts_mean"] == pytest.approx(28 / 6 * k)
    assert bench["minutes_reshare_k"] == pytest.approx(round(k, 4))
    assert bench["prop_ladders"]["pts"]["mean"] > 28 / 6 + 1.0      # the ladder moved with the mean
    assert bench["pts_sd"] == 3.0                                     # width untouched
    assert star["min_mean"] == 36.5 and "minutes_reshare_k" not in star


def test_k_bounds():
    assert R.k_for(None) == 1.0 and R.k_for(0.2) == 1.0 and R.k_for(60.0) == 1.0
    assert 1.0 <= R.k_for(1.0) <= R.K_MAX
    assert R.k_for(36.0) == 1.0                                       # a regular is never cut
    assert all(R.k_for(s / 2) >= 1.0 for s in range(1, 90))


def test_wnba_untouched():
    out = _out(); before = copy.deepcopy(out)
    s = R.apply_nba_minutes_reshare(out, league_code="wnba", build_ladder=build_exact_ladder_payload, env=ON)
    assert s["reason"] == "not nba" and out == before
