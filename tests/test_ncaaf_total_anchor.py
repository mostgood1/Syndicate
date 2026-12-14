"""NCAAF pregame total anchor to the close (`SYNDICATE_NCAAF_TOTAL_CLOSE_ANCHOR`). DEFAULT OFF.

REACHABILITY FIRST: off, the projection is byte-identical whatever market total is
passed; on, the sim's mean total moves toward the market and the margin input is kept.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import generate_smartsim2_ncaaf_projections as G  # noqa: E402
from syndicate.features.ncaaf import total_anchor as A  # noqa: E402

RATINGS = {"Home": (0.3, 0.1), "Away": (-0.1, 0.2)}
CALLS: list[float] = []


def _fake_simulate_game(sim_input, profile=None):
    # Non-linear in the offense level (like the engine: steeper above 0), margin from the DIFFERENCE.
    level = sim_input.home_offense_rating + sim_input.away_offense_rating
    total = int(round(50 + 40 * level + 15 * level * level)) + (sim_input.seed % 5) - 2
    edge = int(round(10 * (sim_input.home_offense_rating - sim_input.away_offense_rating)))
    home = (total + edge) // 2
    return SimpleNamespace(seed=sim_input.seed, final_score={"home": home, "away": total - home},
                           quarter_log=(), input_state={})


@pytest.fixture(autouse=True)
def _engine(monkeypatch):
    monkeypatch.setattr(G, "simulate_game", _fake_simulate_game)
    monkeypatch.setattr(G, "sp_offense_defense_rating", lambda team, index, means: RATINGS[team])
    monkeypatch.setattr(G, "_total_level_shrink", lambda: 1.0)
    monkeypatch.delenv(A.ENV, raising=False)
    monkeypatch.delenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, raising=False)
    monkeypatch.delenv("SYNDICATE_NCAAF_DRIVE_PRIORS", raising=False)


def _project(market_total=None, seeds=40):
    return G.build_projection(season=2026, week=16, home_team="Home", away_team="Away", game_id="g",
                              ppa_index={}, rating_source="test", seeds=seeds, sp_index={"x": (0, 0)},
                              market_total=market_total)


def _fields(p):
    return (p.home_score_mean, p.away_score_mean, p.margin_mean, p.total_mean, p.total_stdev, p.rating_source)


@pytest.mark.parametrize("raw,expected", [(None, 0.0), ("", 0.0), ("x", 0.0), ("nan", 0.0), ("0", 0.0),
                                          ("0.5", 0.5), ("1", 1.0), ("3", 1.0), ("-1", 0.0)])
def test_alpha_parsing_absent_and_garbage_are_off(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv(A.ENV, raising=False)
    else:
        monkeypatch.setenv(A.ENV, raw)
    assert A.anchor_alpha() == expected


def test_OFF_is_byte_identical_whatever_market_total_is_passed():
    base = _fields(_project())
    assert _fields(_project(market_total=75.5)) == base
    assert "close_anchor" not in base[-1]


def test_REACHABILITY_on_moves_the_total_to_the_market(monkeypatch):
    off = _project(market_total=70.0)
    monkeypatch.setenv(A.ENV, "1")
    on = _project(market_total=70.0)
    assert off.total_mean < 60.0
    assert abs(on.total_mean - 70.0) < 2.5, on.total_mean
    assert "+close_anchor_1" in on.rating_source
    # the margin input (offense DIFFERENCE) is untouched
    assert abs(on.margin_mean - off.margin_mean) < 1.0


def test_half_alpha_goes_half_way(monkeypatch):
    off = _project(market_total=70.0)
    monkeypatch.setenv(A.ENV, "0.5")
    half = _project(market_total=70.0)
    mid = off.total_mean + 0.5 * (70.0 - off.total_mean)
    assert abs(half.total_mean - mid) < 2.5, (off.total_mean, half.total_mean)


def test_on_without_a_market_total_changes_nothing_but_the_stamp(monkeypatch):
    off = _project()
    monkeypatch.setenv(A.ENV, "1")
    on = _project()
    assert _fields(on)[:-1] == _fields(off)[:-1]


def test_solver_never_calls_the_pilot_when_off_or_without_market():
    def boom(_s):
        raise AssertionError("pilot ran")
    assert A.solve_offense_shift(boom, 60.0, 0.0).reason == "off"
    assert A.solve_offense_shift(boom, None, 1.0).reason == "no_market_total"
    assert A.solve_offense_shift(boom, "junk", 1.0).reason == "no_market_total"


def test_solver_clamps_a_wild_market_total():
    res = A.solve_offense_shift(lambda s: 50 + 45 * s, 400.0, 1.0)
    assert res.shift == A.MAX_SHIFT and res.reason == "clamped"


def test_solver_within_noise_does_nothing():
    res = A.solve_offense_shift(lambda s: 50 + 45 * s, 50.3, 1.0)
    assert res.shift == 0.0 and res.reason == "within_noise"


def test_solver_flat_engine_keeps_first_step():
    res = A.solve_offense_shift(lambda s: 50.0, 60.0, 1.0)
    assert res.reason == "first_step" and res.shift == pytest.approx(10 / A.INITIAL_SLOPE)
