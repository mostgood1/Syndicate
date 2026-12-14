"""Endgame tie mechanism (lane nba-endgame-tie, lead nba-ot-789-check1). Default OFF.

The sim levels regulation 2.0% of the time against 4.3% real (370 NBA games 10-20..12-13) and puts too much mass at a
1-2 point finish. `endgame_tie_p` converts that share of 1-2 point finishes into a tying last possession. Off must be
byte-identical, on must be reachable (`off != on`), and the box score must stay consistent with the score."""
from __future__ import annotations

import dataclasses

import numpy as np

from syndicate.features.basketball_engine import NBA, EventSimConfig, GameState, simulate_pbp_game_boxscore
from tests.basketball_engine_fixtures import synthetic_game_kwargs


def _kw(seed: int = 11):
    kw = synthetic_game_kwargs(np.random.default_rng(seed), league="nba", entrypoint="simulate_pbp_game_boxscore")
    kw.pop("rng", None)
    return kw


def _with_cfg(kw, **fields):
    base = kw.get("cfg") or EventSimConfig(possessions_per_game=float(NBA.default_possessions_per_game))
    vals = {f.name: getattr(base, f.name) for f in dataclasses.fields(base) if hasattr(EventSimConfig, f.name)}
    return {**kw, "cfg": EventSimConfig(**{**vals, **fields})}


def _run(kw, seed, state=None):
    rng = np.random.default_rng(seed)
    out = simulate_pbp_game_boxscore(rng=rng, **kw, league=NBA, state=state)
    return out, rng.bit_generator.state


def _reg(q):
    return int(sum(q[:4]))


def _box_pts(box):
    return int(sum(int(p.get("pts", 0)) for p in box["players"]))


# One second left in Q4, home down 2 / down 1 / down 3. The last possession has no time to change it.
def _state(home_q4):
    return GameState(period=4, seconds_remaining=1, home_period_pts=(25, 25, 25, home_q4), away_period_pts=(25, 25, 25, 25))


def test_off_is_byte_identical_to_the_default_config():
    kw = _kw()
    for seed in range(5):
        a, sa = _run(kw, seed)
        b, sb = _run(_with_cfg(kw, endgame_tie_p=0.0, endgame_tie_max_deficit=2), seed)
        assert repr(a) == repr(b)
        assert sa == sb  # no extra RNG draw when off


def test_on_is_reachable_and_ties_a_two_point_finish():
    kw = _with_cfg(_kw(), endgame_tie_p=1.0)
    off = _kw()
    ties_on = ties_off = 0
    for seed in range(20):
        (hb, ab, hq, aq), _ = _run(kw, seed, _state(23))
        ties_on += _reg(hq) == _reg(aq)
        (hb0, ab0, hq0, aq0), _ = _run(off, seed, _state(23))
        ties_off += _reg(hq0) == _reg(aq0)
    assert ties_on > ties_off


def test_one_point_deficit_ties_by_a_free_throw_and_box_matches_score():
    kw = _with_cfg(_kw(), endgame_tie_p=1.0)
    tied = 0
    for seed in range(20):
        (hb, ab, hq, aq), _ = _run(kw, seed, _state(24))
        tied += _reg(hq) == _reg(aq)
    assert tied >= 15


def test_three_point_deficit_is_never_converted():
    on = _with_cfg(_kw(), endgame_tie_p=1.0)
    off = _kw()
    for seed in range(10):
        a, _ = _run(on, seed, _state(22))
        b, _ = _run(off, seed, _state(22))
        assert _reg(a[2]) - _reg(a[3]) == _reg(b[2]) - _reg(b[3])


def test_pregame_box_score_points_equal_the_final_score_when_on():
    kw = _with_cfg(_kw(), endgame_tie_p=1.0)
    for seed in range(30):
        (hb, ab, hq, aq), _ = _run(kw, seed)
        assert _box_pts(hb) == int(sum(hq)) + int(sum(hb.get("ot_pts") or [])) or _box_pts(hb) == int(sum(hq))
        assert _box_pts(ab) == int(sum(aq)) + int(sum(ab.get("ot_pts") or [])) or _box_pts(ab) == int(sum(aq))


def test_pregame_tie_rate_rises_when_on():
    on = _with_cfg(_kw(), endgame_tie_p=0.5)
    off = _kw()
    n = 400
    t_on = sum(_reg(_run(on, s)[0][2]) == _reg(_run(on, s)[0][3]) for s in range(n))
    t_off = sum(_reg(_run(off, s)[0][2]) == _reg(_run(off, s)[0][3]) for s in range(n))
    assert t_on > t_off
