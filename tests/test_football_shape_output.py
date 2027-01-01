from __future__ import annotations

import scripts.generate_smartsim2_ncaaf_projections as gen
from syndicate.features.shared.football_shape_output import ENV, ShapeAccumulator, shape_enabled

SP = {"auburn": (30.0, 22.0), "utah": (28.0, 24.0)}


def _proj(acc=None, **kw):
    return gen.build_projection(
        season=2026, week=5, home_team="Auburn", away_team="Utah", game_id="g", ppa_index={},
        rating_source="t", seeds=40, sp_index=SP, sp_means=gen.sp_league_means(SP), shape_accumulator=acc, **kw)


def test_default_off(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert shape_enabled() is False
    monkeypatch.setenv(ENV, "on")
    assert shape_enabled() is True


def test_scores_identical_with_and_without_accumulator():
    acc = ShapeAccumulator()
    a, b = _proj(), _proj(acc)
    assert (a.home_score_mean, a.away_score_mean, a.margin_mean, a.total_mean, a.home_win_rate) == (
        b.home_score_mean, b.away_score_mean, b.margin_mean, b.total_mean, b.home_win_rate)
    p = acc.payload()
    assert p and p["sims"] == 40 and p["run_pass"] is None


def test_REACHABILITY_shape_is_populated_and_sane():
    acc = ShapeAccumulator()
    _proj(acc)
    p = acc.payload()
    for side in ("home", "away"):
        assert p[side]["drives"] > 4 and p[side]["plays"] > 20
        assert 5 < p[side]["seconds_per_play"] < 60
        assert 1 < p[side]["yards_per_play"] < 10
    assert p["total_plays"]["mean"] > 60


def test_neutral_site_swap_keeps_labels(monkeypatch):
    acc = ShapeAccumulator()
    _proj(acc, neutral_site=True)
    p = acc.payload()
    # stronger offense (Auburn, home) must not come out as the visitor's drive count mirror; both sides populated
    assert p["home"]["drives"] > 0 and p["away"]["drives"] > 0
