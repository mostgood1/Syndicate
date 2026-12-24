"""NFL pregame market-total anchor (`nfl/total_anchor.py`): default OFF, reachability, schedule reader."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import generate_smartsim2_nfl_projections as G  # noqa: E402
from syndicate.features.nfl import total_anchor as A  # noqa: E402


def _fake_simulate_game(sim_input, profile=None):
    level = sim_input.home_offense_rating + sim_input.away_offense_rating
    total = int(round(45 + 30 * level + 10 * level * level)) + (sim_input.seed % 5) - 2
    edge = int(round(8 * (sim_input.home_offense_rating - sim_input.away_offense_rating)))
    home = (total + edge) // 2
    return SimpleNamespace(seed=sim_input.seed, final_score={"home": home, "away": total - home},
                           quarter_log=(), input_state={})


@pytest.fixture(autouse=True)
def _engine(monkeypatch):
    monkeypatch.setattr(G, "simulate_game", _fake_simulate_game)
    monkeypatch.setattr(G, "team_rating", lambda team, **kw: ((0.2, 0.1, "t") if team == "H" else (-0.1, 0.2, "t")))
    monkeypatch.setattr(G, "_total_level_shrink", lambda: 1.0)
    monkeypatch.setattr(G, "_drive_priors_enabled", lambda: False)
    monkeypatch.delenv(A.ENV, raising=False)


def _project(market_total=None, seeds=40):
    return G.build_projection(season=2026, week=16, home_team="H", away_team="A", game_id="g",
                              current_plays=[], prior_plays=[], seeds=seeds, market_total=market_total)[0]


def _fields(p):
    return (p.home_score_mean, p.away_score_mean, p.margin_mean, p.total_mean, p.total_stdev, p.rating_source)


@pytest.mark.parametrize("raw,expected", [(None, 0.0), ("", 0.0), ("x", 0.0), ("nan", 0.0), ("0", 0.0),
                                          ("0.5", 0.5), ("1", 1.0), ("3", 1.0), ("-1", 0.0)])
def test_alpha_parsing_absent_and_garbage_are_off(raw, expected):
    env = {} if raw is None else {A.ENV: raw}
    assert A.anchor_alpha(env) == expected


def test_OFF_is_byte_identical_whatever_market_total_is_passed():
    base = _fields(_project())
    assert _fields(_project(market_total=60.5)) == base
    assert "market_total_anchor" not in base[-1]


def test_REACHABILITY_on_moves_the_total_to_the_market(monkeypatch):
    off = _project(market_total=58.0)
    monkeypatch.setenv(A.ENV, "1")
    on = _project(market_total=58.0)
    assert off.total_mean < 50.0
    assert abs(on.total_mean - 58.0) < 2.5, on.total_mean
    assert "+market_total_anchor_1" in on.rating_source
    assert abs(on.margin_mean - off.margin_mean) < 1.0  # the offense DIFFERENCE is untouched


def test_on_without_a_market_total_changes_nothing_but_the_stamp(monkeypatch):
    off = _project()
    monkeypatch.setenv(A.ENV, "1")
    assert _fields(_project())[:-1] == _fields(off)[:-1]


def test_market_totals_by_game_reads_schedule_and_skips_blanks(tmp_path):
    p = tmp_path / "schedule_2026.csv"
    p.write_text("game_id,total_line\n2026_16_A_B,44.5\n2026_16_C_D,\n2026_16_E_F,x\n")
    assert A.market_totals_by_game(p) == {"2026_16_A_B": 44.5}
    assert A.market_totals_by_game(tmp_path / "nope.csv") == {}
