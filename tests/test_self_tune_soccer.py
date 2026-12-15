"""Soccer self-tune declarations: the blend-weight keys are read by the engine (reachability), absent = byte-identical,
the hook is exact at the served L, and the exporter grades freeze rows on a final box through the production join."""
from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

from scripts.self_tune import adapters, run, soccer_rows
from syndicate.features.soccer.sim_engine.soccersim import player_props as pp


def test_declarations_valid_and_target_the_keys_the_engine_reads():
    decls = {d["id"]: d for d in run.load_declarations("soccer")}
    assert set(decls) == {"soccer.own_rate_l_shots", "soccer.own_rate_l_sot"}
    for d in decls.values():
        assert run.validate(d) == []
        assert d["impact"] == "betting"
    assert decls["soccer.own_rate_l_shots"]["target"]["env_key"] == pp._OWN_RATE_L_SHOTS_ENV
    assert decls["soccer.own_rate_l_sot"]["target"]["env_key"] == pp._OWN_RATE_L_SOT_ENV
    assert decls["soccer.own_rate_l_shots"]["current"]["default"] == pp._OWN_RATE_L_SHOTS
    assert decls["soccer.own_rate_l_sot"]["current"]["default"] == pp._OWN_RATE_L_SOT


def test_weight_env_absent_or_invalid_is_the_constant():
    for raw in (None, "", " ", "abc", "-0.1", "1.5", "nan"):
        env = {} if raw is None else {pp._OWN_RATE_L_SHOTS_ENV: raw}
        with mock.patch.dict("os.environ", env, clear=False):
            if raw is None:
                import os
                os.environ.pop(pp._OWN_RATE_L_SHOTS_ENV, None)
            assert pp._own_rate_weight(pp._OWN_RATE_L_SHOTS_ENV, 0.48) == 0.48
    with mock.patch.dict("os.environ", {pp._OWN_RATE_L_SHOTS_ENV: "0.3"}):
        assert pp._own_rate_weight(pp._OWN_RATE_L_SHOTS_ENV, 0.48) == 0.3


def test_hook_exact_at_served_l_and_moves_elsewhere():
    row = {"line": 1.5, "p0": 0.31, "model": 1.0, "own": 2.0, "l0": 0.48}
    assert abs(soccer_rows.predict_shots([row], 0.48)[0] - 0.31) < 1e-12
    assert soccer_rows.predict_shots([row], 0.2)[0] > soccer_rows.predict_shots([row], 0.8)[0]  # own mean is higher
    assert 0.0 <= soccer_rows.predict_shots([row], 0.0)[0] <= 1.0


def test_over_is_poisson_tail():
    assert abs(soccer_rows._over(0.5, 1.0) - (1 - 2.718281828459045 ** -1)) < 1e-9
    assert soccer_rows._over(0.5, 0.0) == 0.0


def _write(p: Path, payload) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload), encoding="utf-8")


def test_export_grades_a_freeze_row_and_feeds_the_adapter(tmp_path: Path):
    d = "2026-12-12"
    api = tmp_path / "soccer_source" / "epl" / "api"
    note = {"model_shots": 1.0, "own_shots": 2.0, "L_shots": 0.48, "model_sot": 0.4, "own_sot": 0.8, "L_sot": 0.66}
    _write(api / "recommendations" / f"recommendations_prekickoff_{d}.local-refresh-worker.json", {"matches": {"E1": {
        "player_props": [{"player_id": "u1", "player_name": "Alex Striker", "own_rate_blend": note,
                          "shots_over_probabilities": {"0.5": 0.6, "1.5": 0.3},
                          "shots_on_target_over_probabilities": {"0.5": 0.4}},
                         {"player_id": "u2", "player_name": "No Blend", "shots_over_probabilities": {"0.5": 0.5}}]}}})
    _write(api / "live_state" / f"live_state_{d}.json", {"match_box": {"E1": {
        "final": True, "status_state": "post", "home_team": "A", "away_team": "B",
        "players": {"home": {"team": "A", "players": [
            {"player_id": "9", "player_name": "Alex Striker", "appeared": True, "minutes": 90.0,
             "shots": 2.0, "shots_on_target": 0.0, "goals": 0.0, "assists": 0.0}]}, "away": {"team": "B", "players": []}}}}})
    out = soccer_rows.export(tmp_path, d, d)
    assert out["written"]["shots"]["rows"] == 2 and out["written"]["sot"]["rows"] == 1
    rows = [json.loads(x) for x in soccer_rows.rows_path(tmp_path, "shots").read_text().splitlines()]
    assert {(r["line"], r["y"]) for r in rows} == {(0.5, 1.0), (1.5, 1.0)}
    games = adapters.rows_jsonl_games(soccer_rows.rows_path(tmp_path, "shots"),
                                      {"predict": "scripts.self_tune.soccer_rows:predict_shots"})
    assert len(games) == 1 and games[0]["rows"] == 2


def test_setting_the_weight_moves_the_ladder_and_absent_is_unchanged():
    from tests.test_soccer_own_rate_blend import _distribution, _profiles
    import os

    def ladder(env):
        with mock.patch.dict("os.environ", env, clear=False):
            for k in (pp._OWN_RATE_L_SHOTS_ENV, pp._OWN_RATE_L_SOT_ENV):
                if k not in env:
                    os.environ.pop(k, None)
            proj = pp.project_player_props(_distribution(), _profiles(True)[0])
            return proj.shots_over_probabilities, proj.shots_on_target_over_probabilities

    base = ladder({})
    assert ladder({pp._OWN_RATE_L_SHOTS_ENV: "0.48", pp._OWN_RATE_L_SOT_ENV: "0.66"}) == base
    moved = ladder({pp._OWN_RATE_L_SHOTS_ENV: "0.1"})
    assert moved[0] != base[0] and moved[1] == base[1]
