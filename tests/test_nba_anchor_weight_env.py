"""SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W / SYNDICATE_NBA_SIM_MARGIN_ANCHOR_W (lane nba-self-tune-anchor, 2026-12-15):
scalar NBA pregame anchor weights for the self-tune loop. Absent = byte-identical; set = reachable; NBA only."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import syndicate.features.shared.basketball_props_smart_sim as smart_sim

KEYS = ("SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W", "SYNDICATE_NBA_SIM_MARGIN_ANCHOR_W", smart_sim._MARKET_ANCHOR_ENV_LOCAL)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)


def _inp(team_h="BOS", team_a="NYK"):
    return smart_sim.GameInputsLocal(
        date="2026-12-10",
        home=smart_sim.TeamContextLocal(team=team_h, pace=99.0, off_rating=118.0, def_rating=112.0),
        away=smart_sim.TeamContextLocal(team=team_a, pace=99.0, off_rating=114.0, def_rating=115.0),
        market_total=221.5, market_home_spread=-4.5)


def _sim(tmp_path: Path, league=None):
    np.random.seed(7)
    return smart_sim._simulate_quarters_local(processed_root=tmp_path, inp=_inp(),
                                              league=league or smart_sim._NBA_LEAGUE_LOCAL, n_samples=800)


def _key(q):
    return ([(x.home_pts_mu, x.away_pts_mu, x.home_pts_sigma, x.corr) for x in q.quarters], q.final_total_mu,
            q.final_margin_mu, q.market_anchor)


def test_absent_blank_and_invalid_are_byte_identical(tmp_path, monkeypatch):
    base = _key(_sim(tmp_path))
    assert "weight_env" not in base[-1]
    for v in ("", "  ", "abc", "1.5", "-0.1", "nan"):
        monkeypatch.setenv("SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W", v)
        monkeypatch.setenv("SYNDICATE_NBA_SIM_MARGIN_ANCHOR_W", v)
        assert _key(_sim(tmp_path)) == base, v


def test_set_values_reach_the_anchor(tmp_path, monkeypatch):
    off = _sim(tmp_path).market_anchor
    monkeypatch.setenv("SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W", "1.0")
    monkeypatch.setenv("SYNDICATE_NBA_SIM_MARGIN_ANCHOR_W", "0.0")
    on = _sim(tmp_path).market_anchor
    assert on != off
    assert on["total_w"] == 1.0 and on["margin_w"] == 0.0
    assert on["weight_env"] == {"total_w": 1.0, "margin_w": 0.0}
    assert on["anchored_total"] == pytest.approx(221.5)
    # margin w = 0: the raw margin, up to the total rescale (home and away scaled together)
    assert on["anchored_margin"] == pytest.approx(on["model_margin_raw"], abs=0.05)


def test_one_key_alone(tmp_path, monkeypatch):
    off = _sim(tmp_path).market_anchor
    monkeypatch.setenv("SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W", "0.9")
    on = _sim(tmp_path).market_anchor
    assert on["total_w"] == 0.9 and on["margin_w"] == off["margin_w"]


def test_wnba_and_explicit_flag_ignore_the_keys(tmp_path, monkeypatch):
    wnba = _key(_sim(tmp_path, smart_sim._WNBA_LEAGUE_LOCAL))
    monkeypatch.setenv("SYNDICATE_NBA_SIM_TOTAL_ANCHOR_W", "1.0")
    assert _key(_sim(tmp_path, smart_sim._WNBA_LEAGUE_LOCAL)) == wnba
    monkeypatch.setenv(smart_sim._MARKET_ANCHOR_ENV_LOCAL, "weights:0.5,0.5")
    rec = _sim(tmp_path).market_anchor
    assert rec["total_w"] == 0.5 and "weight_env" not in rec
