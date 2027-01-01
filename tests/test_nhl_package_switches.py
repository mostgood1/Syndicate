"""NHL package switches: all default OFF; off == baseline; on != off (reachability); each switch alone."""
from __future__ import annotations

import csv
from dataclasses import replace

import pytest

from syndicate.features.nhl import package_switches as pkg
from syndicate.features.nhl.sim_engine.hockeysim import adapters
from syndicate.features.nhl.sim_engine.hockeysim import (
    HockeyGameFeatures, HockeyMarketLines, HockeyTeamFeatures, build_game_prediction,
)

ENVS = (pkg.REST_ENV, pkg.TIE_ENV, pkg.OT_ENV, adapters.TIE_WEIGHT_ENV)


def _game(hname="A", aname="B"):
    def team(n, lam):
        return HockeyTeamFeatures(name=n, period_goal_lambdas=(lam, lam, lam), goals_per_60=3.1)
    return HockeyGameFeatures(game_pk="1", date="2027-01-05", home=team(hname, 1.0), away=team(aname, 0.9),
                              market=HockeyMarketLines(total_line=6.5, puck_line=-1.5))


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ENVS:
        monkeypatch.delenv(k, raising=False)


def _row(g, **kw):
    return build_game_prediction(g, n_sims=20000, **kw)


def test_all_off_by_default():
    assert not (pkg.rest_enabled() or pkg.tie_enabled() or pkg.ot_enabled())
    assert pkg.tie_weight_multiseason(0.7539) == 0.7539
    assert pkg.ot_home_win_prob(0.5, 3.0, 2.0) == 0.5


def test_tie_switch_changes_ties_only(monkeypatch):
    g = _game()
    base = _row(g)
    monkeypatch.setenv(pkg.TIE_ENV, "on")
    on = _row(g)
    assert on.p_home_ml != base.p_home_ml or on.model_total != base.model_total
    assert on.model_total < base.model_total          # fewer ties: fewer overtime goals credited


def test_ot_switch_moves_favourite(monkeypatch):
    g = _game()
    g = replace(g, home=replace(g.home, period_goal_lambdas=(1.4, 1.4, 1.4)))
    base = _row(g)
    monkeypatch.setenv(pkg.OT_ENV, "on")
    on = _row(g)
    assert on.p_home_ml > base.p_home_ml


def test_ot_winner_formula():
    import os
    os.environ[pkg.OT_ENV] = "on"
    try:
        assert pkg.ot_home_win_prob(0.5, 3.0, 3.0) > 0.5          # home edge alone is not enough: intercept > 0
        assert pkg.ot_home_win_prob(0.5, 4.0, 2.0) > pkg.ot_home_win_prob(0.5, 3.0, 3.0) > pkg.ot_home_win_prob(0.5, 2.0, 4.0)
    finally:
        del os.environ[pkg.OT_ENV]


def test_explicit_tie_override_wins(monkeypatch):
    g = _game()
    monkeypatch.setenv(adapters.TIE_WEIGHT_ENV, "0.3")
    a = _row(g)
    monkeypatch.setenv(pkg.TIE_ENV, "on")
    b = _row(g)
    assert a.p_home_ml == b.p_home_ml


def _write_prev(tmp_path, pairs):
    with open(tmp_path / "predictions_2027-01-04.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["home", "away"])
        w.writeheader()
        for h, a in pairs:
            w.writerow({"home": h, "away": a})


def test_rest_off_is_identity(tmp_path):
    _write_prev(tmp_path, [("A", "X")])
    games = [_game()]
    assert pkg.apply_rest_terms(games, "2027-01-05", tmp_path) == games


def test_rest_home_b2b_lowers_home_keeps_total(tmp_path, monkeypatch):
    monkeypatch.setenv(pkg.REST_ENV, "on")
    _write_prev(tmp_path, [("A", "X")])
    g = _game()
    out = pkg.apply_rest_terms([g], "2027-01-05", tmp_path)[0]
    h0, a0 = sum(g.home.period_goal_lambdas), sum(g.away.period_goal_lambdas)
    h1, a1 = sum(out.home.period_goal_lambdas), sum(out.away.period_goal_lambdas)
    assert h1 < h0 and a1 > a0 and abs((h1 + a1) - (h0 + a0)) < 1e-9
    assert abs((h1 - a1) - (h0 - a0) - pkg.H_B2B_MARGIN) < 1e-9


def test_rest_away_b2b_and_both(tmp_path, monkeypatch):
    monkeypatch.setenv(pkg.REST_ENV, "on")
    _write_prev(tmp_path, [("X", "B"), ("A", "Y")])
    g = _game()
    out = pkg.apply_rest_terms([g], "2027-01-05", tmp_path)[0]
    d0 = sum(g.home.period_goal_lambdas) - sum(g.away.period_goal_lambdas)
    d1 = sum(out.home.period_goal_lambdas) - sum(out.away.period_goal_lambdas)
    assert abs((d1 - d0) - (pkg.H_B2B_MARGIN + pkg.A_B2B_MARGIN)) < 1e-9


def test_rest_missing_previous_file_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv(pkg.REST_ENV, "on")
    games = [_game()]
    assert pkg.apply_rest_terms(games, "2027-01-05", tmp_path) == games


def test_rest_reaches_served_number(tmp_path, monkeypatch):
    monkeypatch.setenv(pkg.REST_ENV, "on")
    _write_prev(tmp_path, [("A", "X")])
    g = _game()
    on = _row(pkg.apply_rest_terms([g], "2027-01-05", tmp_path)[0])
    assert on.p_home_ml < _row(g).p_home_ml


def test_off_is_byte_identical_to_calibrated_baseline():
    g = _game()
    a = build_game_prediction(g, n_sims=20000)
    b = build_game_prediction(g, n_sims=20000, calibration=dict(adapters.NHL_GAME_MARKET_CALIBRATION))
    assert a == b


def test_tie_switch_hits_five_season_rate(monkeypatch):
    monkeypatch.setenv("SYNDICATE_NHL_TEAM_GOAL_PMFS", "1")
    g = _game()
    off = build_game_prediction(g, n_sims=40000).team_goal_pmfs["reg"]["tie"]
    monkeypatch.setenv(pkg.TIE_ENV, "on")
    on = build_game_prediction(g, n_sims=40000).team_goal_pmfs["reg"]["tie"]
    assert on < off - 0.015


# ---- fifth switch: strength stretch (game-line projection regression 0.25 -> 0.0) --------------------------------
def test_stretch_off_is_default_profile(monkeypatch):
    from syndicate.features.nhl.sim_engine.hockeysim.projection import NHL_PROJECTION_PROFILE
    monkeypatch.delenv(pkg.STRETCH_ENV, raising=False)
    assert pkg.game_line_profile() is NHL_PROJECTION_PROFILE
    monkeypatch.setenv(pkg.STRETCH_ENV, "on")
    assert pkg.game_line_profile().regression == 0.0
    assert NHL_PROJECTION_PROFILE.regression == 0.25          # the shared default (props, history) is never touched


def test_stretch_reaches_game_lines_and_widens_the_gap(tmp_path, monkeypatch):
    import csv as _csv
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import build_nhl_artifacts as producer
    from syndicate.features.nhl.sim_engine.hockeysim import apply_projection

    home, away, _ = apply_projection(HockeyTeamFeatures(name="New Jersey Devils", abbrev="NJD", xgf_per_60=3.5, xga_per_60=2.7),
                                     HockeyTeamFeatures(name="Philadelphia Flyers", abbrev="PHI", xgf_per_60=2.7, xga_per_60=3.4))
    g = HockeyGameFeatures(game_pk="1", date="2026-10-05", home=home, away=away)
    proc = tmp_path / "data" / "processed"
    proc.mkdir(parents=True)
    with (proc / "team_xg_scoreadj_2026-2027.csv").open("w", encoding="utf-8", newline="") as fh:
        w = _csv.writer(fh)
        w.writerow(["abbr", "xgf60", "xga60", "games"])
        w.writerow(["NJD", 3.5, 2.7, 10])
        w.writerow(["PHI", 2.7, 3.4, 10])
    monkeypatch.delenv(pkg.STRETCH_ENV, raising=False)
    off = producer._apply_scoreadj_xg([g], "2026-10-05", tmp_path)[0]
    monkeypatch.setenv(pkg.STRETCH_ENV, "on")
    on = producer._apply_scoreadj_xg([g], "2026-10-05", tmp_path)[0]
    mo = sum(off.home.period_goal_lambdas) - sum(off.away.period_goal_lambdas)
    mn = sum(on.home.period_goal_lambdas) - sum(on.away.period_goal_lambdas)
    assert mn > mo > 0                      # the better home side is more of a favourite with the switch on
