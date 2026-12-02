"""Additive bonus trips (lane ncaab-bonus-mechanism, 2026-12-02; engine.py loan from basketball-owner).

`bonus_trip_additive_clock_s` 0.0 = OFF = the legacy trip (it replaces the possession). > 0 = the trip charges that
many seconds and the possession then plays on, so the free throws come on top of the shot volume.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from syndicate.features.basketball_engine import EventSimConfig, simulate_pbp_game_boxscore

from tests.test_basketball_engine_bonus import KW, NCAAB, _fta

BASE = EventSimConfig(possessions_per_game=68.0)
LEGACY = replace(BASE, bonus_free_throws=True, bonus_nonshoot_foul_per_poss=0.12)
ADDITIVE = replace(LEGACY, bonus_trip_additive_clock_s=4.0)


def _run(cfg, seed):
    return simulate_pbp_game_boxscore(rng=np.random.default_rng(seed), cfg=cfg, league=NCAAB, **KW)


def _fga(box):
    return sum(int(p.get("fga") or 0) for p in box["players"])


def test_default_is_off():
    assert EventSimConfig().bonus_trip_additive_clock_s == 0.0


def test_off_is_the_legacy_trip_byte_for_byte():
    explicit_off = replace(LEGACY, bonus_trip_additive_clock_s=0.0)
    for seed in range(3):
        assert _run(LEGACY, seed)[2:] == _run(explicit_off, seed)[2:]


def test_reachable_off_is_not_on():
    assert any(_run(LEGACY, s)[2:] != _run(ADDITIVE, s)[2:] for s in range(3))


def test_additive_keeps_shot_volume_and_adds_points():
    """The legacy trip trades shots for free throws; the additive one keeps the shots, so FGA and points are higher."""
    n = 40
    leg = [_run(LEGACY, s) for s in range(n)]
    add = [_run(ADDITIVE, s) for s in range(n)]
    fga = lambda runs: np.mean([_fga(r[0]) + _fga(r[1]) for r in runs])
    pts = lambda runs: np.mean([sum(r[2]) + sum(r[3]) for r in runs])
    fta = lambda runs: np.mean([_fta(r[0]) + _fta(r[1]) for r in runs])
    assert fga(add) > fga(leg) + 2, (fga(leg), fga(add))
    assert pts(add) > pts(leg), (pts(leg), pts(add))
    assert fta(add) > 0.8 * fta(leg)
