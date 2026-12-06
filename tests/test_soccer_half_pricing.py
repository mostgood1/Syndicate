"""Soccer h1/h2 game lines priced from the sim's own per-half scorelines (lane soccer-half-pricing).

`SYNDICATE_SOCCER_HALF_PRICING`: absent = off = no per-half scorelines published, and the board refuses every
h1/h2 row exactly as since 2026-10-13."""
from __future__ import annotations

from random import Random

import pytest

from syndicate.features.shared import soccer_projections as sp
from syndicate.features.soccer.sim_engine.soccersim import distribution as dist
from syndicate.features.soccer.sim_engine.soccersim.contracts import SoccerSimSimulationInput
from syndicate.features.soccer.sim_engine.soccersim.match_simulator import simulate_match

SWITCH = dist.HALF_PRICING_SWITCH
INPUT = SoccerSimSimulationInput(home_team="ARS", away_team="LIV", seed=5)


@pytest.mark.parametrize("value", [None, "", "off", "0", "shadow"])
def test_off_publishes_nothing_new(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)
    out = dist.simulate_match_distribution(INPUT, simulations=12)
    assert out.h1_scoreline_probabilities == {} and out.h2_scoreline_probabilities == {}
    d = out.to_dict()
    assert "h1_scoreline_probabilities" not in d and "h2_scoreline_probabilities" not in d


def test_on_leaves_every_existing_field_identical(monkeypatch):
    monkeypatch.delenv(SWITCH, raising=False)
    off = dist.simulate_match_distribution(INPUT, simulations=12).to_dict()
    monkeypatch.setenv(SWITCH, "on")
    on = dist.simulate_match_distribution(INPUT, simulations=12).to_dict()
    assert {k: v for k, v in on.items() if not k.startswith(("h1_scoreline", "h2_scoreline"))} == off
    for half in ("h1", "h2"):
        probs = on[f"{half}_scoreline_probabilities"]
        assert probs and abs(sum(probs.values()) - 1.0) < 0.01
        mean_home = sum(p * int(k.split("-")[0]) for k, p in probs.items())
        assert abs(mean_home - on[f"mean_{half}_home_goals"]) < 0.01


def test_half_log_goals_are_per_half_not_cumulative():
    """The per-half scorelines are only right if each half_log entry counts that half's goals alone."""
    for seed in range(6):
        out = simulate_match(SoccerSimSimulationInput(home_team="ARS", away_team="LIV", seed=seed), rng=Random(seed))
        halves = {int(h["half"]): h for h in out.half_log}
        assert halves[1]["home_goals"] + halves[2]["home_goals"] == out.final_score["home"]
        assert halves[1]["away_goals"] + halves[2]["away_goals"] == out.final_score["away"]


# ------------------------------------------------------------------------------------------------ the board

H1 = {"0-0": 0.40, "1-0": 0.25, "0-1": 0.15, "1-1": 0.10, "2-0": 0.06, "0-2": 0.04}


def _match(with_halves=True):
    periods = {"h1": {"home_mean": 0.5, "away_mean": 0.4}, "h2": {"home_mean": 0.7, "away_mean": 0.5}}
    if with_halves:
        periods["h1"]["scoreline_probabilities"] = dict(H1)
    return {
        "league": "epl", "match_id": "m1", "simulations": 2000,
        "matchup": {"home_team": "Arsenal", "away_team": "Liverpool"},
        "win_probability": {"home": 0.5, "draw": 0.25, "away": 0.25},
        "team_projection": {"home_mean": 1.6, "away_mean": 1.1, "total_mean": 2.7, "margin_mean": 0.5},
        "spread_distribution": {"home": 0.5, "away": -0.5},
        "total_distribution": {"mean": 2.7, "over_2_5_probability": 0.55, "both_teams_scored_probability": 0.5},
        "scoreline_probabilities": {"1-0": 0.2, "2-1": 0.2, "1-1": 0.2, "0-0": 0.1, "2-0": 0.2, "0-1": 0.1},
        "periods": periods,
    }


class _Index(sp.SoccerProjectionIndex):
    def __init__(self, match):
        super().__init__(leagues=["epl"], matches=1)
        self.m = match

    def match_for(self, row):
        return self.m


def _rows():
    base = {"sport": "soccer", "league": "epl", "home_team": "Arsenal", "away_team": "Liverpool"}
    return [
        {**base, "segment": "h1", "market": "h2h", "side": "home"},
        {**base, "segment": "h1", "market": "totals", "side": "over", "line": 0.5},
        {**base, "segment": "h1", "market": "totals", "side": "over", "line": 1.5},
        {**base, "segment": "h1", "market": "spreads", "side": "home", "line": 0.5},   # away frame (#262): home -0.5
        {**base, "segment": "h1", "market": "player_shots", "player_name": "X", "side": "over", "line": 0.5},
        {**base, "segment": "h2", "market": "h2h", "side": "home"},
    ]


def _attach(monkeypatch, value, match=None):
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)
    rows = _rows()
    report = sp.attach_soccer_projections(rows, _Index(match or _match()))
    return rows, report


def test_off_refuses_every_half_row_as_before(monkeypatch):
    rows, report = _attach(monkeypatch, None)
    assert report["non_full_segment_rows"] == 6 and "half_pricing" not in report
    assert report["rows_with_projection"] == 0


def test_on_prices_h1_game_lines_from_the_half_scorelines(monkeypatch):
    rows, report = _attach(monkeypatch, "on")
    by = {(r["segment"], r["market"], r.get("line")): r for r in rows}
    proj = lambda r: r.get("projection") or r.get("model_projection") or {}
    h2h = proj(by[("h1", "h2h", None)])
    assert h2h, sorted(by[("h1", "h2h", None)])
    assert abs(h2h["model_prob_over"] - 0.31) < 1e-6                     # 1-0 + 2-0 = 0.31, not the full-match 0.5
    assert abs(h2h["draw_probability"] - 0.50) < 1e-6
    assert abs(proj(by[("h1", "totals", 0.5)])["model_prob_over"] - 0.60) < 1e-6     # 1 - P(0-0)
    assert abs(proj(by[("h1", "totals", 1.5)])["model_prob_over"] - 0.20) < 1e-6     # 1-1, 2-0, 0-2
    assert abs(proj(by[("h1", "spreads", 0.5)])["model_prob_over"] - 0.31) < 1e-6        # home wins the half
    assert not proj(by[("h1", "player_shots", 0.5)])                     # no per-half player model: still refused
    assert not proj(by[("h2", "h2h", None)])                             # no h2 scorelines published: refused
    assert report["half_pricing"] == {"rows_considered": 4, "rows_projected": 4, "no_half_scorelines": 1}


def test_on_without_published_halves_stays_refused(monkeypatch):
    rows, report = _attach(monkeypatch, "on", _match(with_halves=False))
    assert report["rows_with_projection"] == 0
    assert report["half_pricing"]["no_half_scorelines"] == 5


def test_adapter_carries_the_half_scorelines_only_when_published(monkeypatch):
    from syndicate.features.soccer import adapters

    src = open(adapters.__file__, encoding="utf-8").read()
    assert "h1_scoreline_probabilities" in src and "h2_scoreline_probabilities" in src
