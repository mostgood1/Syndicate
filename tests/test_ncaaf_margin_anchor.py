"""NCAAF pregame MARGIN anchor to the close (`SYNDICATE_NCAAF_MARGIN_CLOSE_ANCHOR`). DEFAULT OFF.

REACHABILITY FIRST: off, the projection is byte-identical whatever market margin is
passed; on, the sim's mean margin moves toward the market while the total holds.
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
HOME_FIELD = 3


def _fake_simulate_game(sim_input, profile=None):
    # Total from the level, margin from the offense DIFFERENCE plus a home-field edge
    # (so a neutral-site pilot that skipped the swap would anchor to the wrong place).
    level = sim_input.home_offense_rating + sim_input.away_offense_rating
    total = int(round(50 + 40 * level)) + (sim_input.seed % 5) - 2
    edge = int(round(30 * (sim_input.home_offense_rating - sim_input.away_offense_rating))) + HOME_FIELD
    home = (total + edge) // 2
    return SimpleNamespace(seed=sim_input.seed, final_score={"home": home, "away": total - home},
                           quarter_log=(), input_state={})


@pytest.fixture(autouse=True)
def _engine(monkeypatch):
    monkeypatch.setattr(G, "simulate_game", _fake_simulate_game)
    monkeypatch.setattr(G, "sp_offense_defense_rating", lambda team, index, means: RATINGS[team])
    monkeypatch.setattr(G, "_total_level_shrink", lambda: 1.0)
    monkeypatch.delenv(A.ENV, raising=False)
    monkeypatch.delenv(A.MARGIN_ENV, raising=False)
    monkeypatch.delenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, raising=False)
    monkeypatch.delenv("SYNDICATE_NCAAF_DRIVE_PRIORS", raising=False)


def _project(market_margin=None, market_total=None, seeds=40, neutral=False):
    return G.build_projection(season=2026, week=16, home_team="Home", away_team="Away", game_id="g",
                              ppa_index={}, rating_source="test", seeds=seeds, sp_index={"x": (0, 0)},
                              market_total=market_total, market_margin=market_margin, neutral_site=neutral)


def _fields(p):
    return (p.home_score_mean, p.away_score_mean, p.margin_mean, p.total_mean, p.margin_stdev, p.rating_source)


@pytest.mark.parametrize("raw,expected", [(None, 0.0), ("", 0.0), ("x", 0.0), ("nan", 0.0), ("0", 0.0),
                                          ("0.5", 0.5), ("1", 1.0), ("3", 1.0), ("-1", 0.0)])
def test_alpha_parsing_absent_and_garbage_are_off(monkeypatch, raw, expected):
    if raw is not None:
        monkeypatch.setenv(A.MARGIN_ENV, raw)
    assert A.margin_anchor_alpha() == expected


def test_OFF_is_byte_identical_whatever_market_margin_is_passed():
    base = _fields(_project())
    assert _fields(_project(market_margin=-20.0)) == base
    assert _fields(_project(market_margin=35.0)) == base


def test_REACHABILITY_on_moves_the_margin_to_the_market_and_keeps_the_total(monkeypatch):
    off = _project(market_margin=-6.0)
    monkeypatch.setenv(A.MARGIN_ENV, "1")
    on = _project(market_margin=-6.0)
    assert _fields(on) != _fields(off)
    assert abs(off.margin_mean - (-6.0)) > 10
    assert abs(on.margin_mean - (-6.0)) < 1.0
    assert abs(on.total_mean - off.total_mean) < 1.0  # antisymmetric: the level is kept
    assert "+margin_anchor_1" in on.rating_source


def test_half_alpha_goes_half_way(monkeypatch):
    off = _project()
    monkeypatch.setenv(A.MARGIN_ENV, "0.5")
    on = _project(market_margin=-6.0)
    assert abs(on.margin_mean - (off.margin_mean + 0.5 * (-6.0 - off.margin_mean))) < 1.0


def test_on_without_a_market_margin_changes_nothing_but_the_stamp(monkeypatch):
    off = _project()
    monkeypatch.setenv(A.MARGIN_ENV, "1")
    on = _project(market_margin=None)
    assert _fields(on)[:-1] == _fields(off)[:-1]


def test_NEUTRAL_site_pilot_uses_the_same_swap_as_the_real_seeds(monkeypatch):
    monkeypatch.setenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, "1")
    off = _project(neutral=True)
    assert "+neutral_site_symmetric" in off.rating_source
    monkeypatch.setenv(A.MARGIN_ENV, "1")
    on = _project(market_margin=2.0, neutral=True)
    # A pilot without the swap would carry +HOME_FIELD the real run averages out,
    # and land about HOME_FIELD points off the market.
    assert abs(on.margin_mean - 2.0) < 1.0


def test_both_anchors_together_hit_both_targets(monkeypatch):
    monkeypatch.setenv(A.ENV, "1")
    monkeypatch.setenv(A.MARGIN_ENV, "1")
    on = _project(market_margin=-6.0, market_total=62.0)
    assert abs(on.margin_mean - (-6.0)) < 1.0
    assert abs(on.total_mean - 62.0) < 1.5
    assert on.rating_source.endswith("+close_anchor_1+margin_anchor_1+close_anchor_resolved")


def test_total_is_RE_SOLVED_after_a_convex_margin_shift(monkeypatch):
    # A convex engine: each team's points rise faster than linearly in its own offense, so home +d / away -d
    # raises the total. Without the re-solve the total misses the market by the convexity term.
    def convex(sim_input, profile=None):
        h = 25 + 15 * sim_input.home_offense_rating + 10 * sim_input.home_offense_rating ** 2 + HOME_FIELD / 2
        a = 25 + 15 * sim_input.away_offense_rating + 10 * sim_input.away_offense_rating ** 2 - HOME_FIELD / 2
        jitter = (sim_input.seed % 3) - 1
        return SimpleNamespace(seed=sim_input.seed, final_score={"home": h + jitter, "away": a},
                               quarter_log=(), input_state={})

    monkeypatch.setattr(G, "simulate_game", convex)
    monkeypatch.setenv(A.ENV, "1")
    monkeypatch.setenv(A.MARGIN_ENV, "1")
    on = _project(market_margin=25.0, market_total=60.0)
    assert abs(on.margin_mean - 25.0) < 3.0  # the re-solve moves the margin by a second-order amount only
    assert abs(on.total_mean - 60.0) < 1.0
    assert "+close_anchor_resolved" in on.rating_source


def test_no_resolve_when_the_total_anchor_is_off(monkeypatch):
    monkeypatch.setenv(A.MARGIN_ENV, "1")
    on = _project(market_margin=-6.0, market_total=62.0)
    assert "close_anchor_resolved" not in on.rating_source


def test_solver_never_calls_the_pilot_when_off_or_without_market():
    def boom(_):
        raise AssertionError("pilot ran")

    assert A.solve_margin_shift(boom, -7.0, 0.0).reason == "off"
    assert A.solve_margin_shift(boom, None, 1.0).reason == "no_market_margin"
    assert A.solve_margin_shift(boom, float("nan"), 1.0).reason == "no_market_margin"


def test_solver_accepts_a_zero_market_margin():
    # A pick'em is a real market (0.0), not a missing one.
    result = A.solve_margin_shift(lambda d: 4.0 + 45.0 * d, 0.0, 1.0)  # slope inside the bounds
    assert result.reason == "solved"
    assert abs(4.0 + 45.0 * result.shift) < 1e-9


def test_solver_bounds_a_noisy_secant_slope():
    # A pilot whose second reading is noise-dominated (slope ~400) must not shrink the step to nothing.
    calls = iter([3.0, 3.0 + 400.0 * (2.0 / A.MARGIN_INITIAL_SLOPE)])
    result = A.solve_margin_shift(lambda d: next(calls), 5.0, 1.0)
    assert result.reason == "solved_bounded_slope"
    d1 = 2.0 / A.MARGIN_INITIAL_SLOPE
    m1 = 3.0 + 400.0 * d1
    assert result.shift == pytest.approx(d1 + (5.0 - m1) / A.MARGIN_SLOPE_BOUNDS[1])


def test_solver_clamps_a_wild_market_margin():
    result = A.solve_margin_shift(lambda d: 45.0 * d, 80.0, 1.0)
    assert result.reason == "clamped" and result.shift == A.MARGIN_MAX_SHIFT


def test_solver_within_noise_does_nothing():
    result = A.solve_margin_shift(lambda d: 3.0 + 45.0 * d, 3.2, 1.0)
    assert result.reason == "within_noise" and result.shift == 0.0


def test_apply_is_antisymmetric():
    assert A.apply_margin_shift(0.3, -0.1, 0.05) == (0.35, pytest.approx(-0.15))
    assert A.apply_margin_shift(0.3, -0.1, 0.0) == (0.3, -0.1)
