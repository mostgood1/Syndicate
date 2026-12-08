"""Neutral-site symmetrisation in the NCAAF pregame generator (`SYNDICATE_NCAAF_NEUTRAL_SITE_SYMMETRIC`). DEFAULT OFF.

THE BUG (measured 2026-12-05 on the fleet). The engine is not symmetric in the home/away slot (H4: with
`possession_aware_priors` off, every drive reads the HOME team's offense and defense). Same ratings, labels
swapped: Indiana-UCLA total 53.2 vs 38.9. CFBD's home label at a neutral site is arbitrary, so the projection
depended on it. The fake engine below has the same property: only the home slot's ratings set the total.

REACHABILITY FIRST: off (or on, at a campus site) the label still decides the answer; on at a neutral site the
two labellings give mirror-image projections.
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

RATINGS = {"Strong": (0.8, 0.8), "Weak": (-0.1, 0.7)}


def _fake_simulate_game(sim_input, profile=None):
    # Home-slot-biased like H4: the total comes from the HOME team's ratings only; the margin is fair.
    total = 40 + int(round(20 * (sim_input.home_offense_rating + sim_input.home_defense_rating))) + (sim_input.seed % 3)
    edge = int(round(10 * (sim_input.home_offense_rating - sim_input.away_offense_rating)))
    home = (total + edge) // 2
    away = total - home
    quarter_log = tuple(
        {"quarter": q, "home_points": home if q == 1 else 0, "away_points": away if q == 1 else 0} for q in (1, 2, 3, 4)
    )
    return SimpleNamespace(seed=sim_input.seed, final_score={"home": home, "away": away}, quarter_log=quarter_log,
                           input_state={})


@pytest.fixture(autouse=True)
def _engine(monkeypatch):
    monkeypatch.setattr(G, "simulate_game", _fake_simulate_game)
    monkeypatch.setattr(G, "sp_offense_defense_rating", lambda team, index, means: RATINGS[team])
    monkeypatch.setattr(G, "_total_level_shrink", lambda: 1.0)
    monkeypatch.delenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, raising=False)
    monkeypatch.delenv("SYNDICATE_NCAAF_DRIVE_PRIORS", raising=False)


def _project(home, away, *, neutral, seeds=40, accumulator=None):
    return G.build_projection(season=2026, week=14, home_team=home, away_team=away, game_id="g", ppa_index={},
                              rating_source="test", seeds=seeds, sp_index={"x": (0, 0)}, neutral_site=neutral,
                              segment_accumulator=accumulator)


def test_REACHABILITY_off_the_label_still_decides(monkeypatch):
    monkeypatch.setenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, "off")
    a = _project("Strong", "Weak", neutral=True)
    b = _project("Weak", "Strong", neutral=True)
    assert abs(a.total_mean - b.total_mean) > 10
    assert "neutral_site_symmetric" not in a.rating_source


def test_REACHABILITY_on_at_a_neutral_site_the_label_does_not_matter(monkeypatch):
    monkeypatch.setenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, "on")
    a = _project("Strong", "Weak", neutral=True)
    b = _project("Weak", "Strong", neutral=True)
    assert a.total_mean == pytest.approx(b.total_mean, abs=1e-9)
    assert a.home_score_mean == pytest.approx(b.away_score_mean, abs=1e-9)
    assert a.margin_mean == pytest.approx(-b.margin_mean, abs=1e-9)
    assert a.rating_source.endswith("+neutral_site_symmetric")


def test_on_at_a_campus_site_is_unchanged(monkeypatch):
    monkeypatch.setenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, "off")
    off = _project("Strong", "Weak", neutral=False)
    monkeypatch.setenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, "on")
    on = _project("Strong", "Weak", neutral=False)
    assert (on.home_score_mean, on.away_score_mean, on.total_mean) == (off.home_score_mean, off.away_score_mean,
                                                                       off.total_mean)
    assert "neutral_site_symmetric" not in on.rating_source


def test_on_the_segment_accumulator_sees_swapped_seeds_in_the_listed_orientation(monkeypatch):
    monkeypatch.setenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, "on")
    acc = G.FootballSegmentAccumulator()
    projection = _project("Strong", "Weak", neutral=True, seeds=10, accumulator=acc)
    full = acc._segments["full"]
    assert acc.sims == 10
    assert full.home_points_sum / 10 == pytest.approx(projection.home_score_mean)
    assert full.away_points_sum / 10 == pytest.approx(projection.away_score_mean)


def test_absent_is_on(monkeypatch):
    monkeypatch.delenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, raising=False)
    assert G.neutral_site_symmetric_enabled() is True


@pytest.mark.parametrize("value", ["off", "0", "false", "no"])
def test_switch_values_that_are_off(monkeypatch, value):
    monkeypatch.setenv(G.NEUTRAL_SITE_SYMMETRIC_ENV, value)
    assert G.neutral_site_symmetric_enabled() is False
