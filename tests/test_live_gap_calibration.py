"""live_gap_calibration (lane layer2-rail-monitor, 2026-12-02): the gap-size live shrink, default off."""
from __future__ import annotations

import math

import pytest

from syndicate.features.shared import cell_calibration as cc
from syndicate.features.shared import live_gap_calibration as gap

ON = {gap.SWITCH: "on"}


def test_absent_switch_is_off_and_returns_none():
    assert gap.live_probability("ncaab", "spreads", "full", 0.70, 0.50, env={}) is None
    assert gap.live_probability("ncaab", "spreads", "full", 0.70, 0.50, env={gap.SWITCH: "off"}) is None


def test_off_differs_from_on_on_a_served_cell():
    """Reachability: the same line is moved only with the switch on (off != on)."""
    off = gap.live_probability("ncaab", "spreads", "full", 0.70, 0.50, env={})
    on = gap.live_probability("ncaab", "spreads", "full", 0.70, 0.50, env=ON)
    assert off is None and on is not None
    p, stamp = on
    assert stamp["cell"] == "ncaab|spread|12pp+"
    assert stamp["k"] == gap.FROZEN_TABLE["ncaab|spread|12pp+"]
    assert 0.50 < p < 0.70


@pytest.mark.parametrize("gap_pp,label", [(0.0, "0-3pp"), (2.99, "0-3pp"), (3.0, "3-5pp"), (4.99, "3-5pp"),
                                          (5.0, "5-8pp"), (8.0, "8-12pp"), (11.99, "8-12pp"), (12.0, "12pp+"),
                                          (40.0, "12pp+")])
def test_bucket_edges_match_the_fit(gap_pp, label):
    assert gap.gap_bucket(gap_pp) == label


def test_matches_cell_calibration_transform():
    p, stamp = gap.live_probability("nba", "spreads_alt", "full", 0.62, 0.50, env=ON)
    assert stamp["cell"] == "nba|spread_alt|12pp+"
    assert math.isclose(p, cc.calibrate(0.62, 0.50, stamp["k"]), rel_tol=1e-12)


def test_gap_is_symmetric_for_both_sides():
    a = gap.cell_of("ncaab", "totals", "full", 0.58, 0.48)
    b = gap.cell_of("ncaab", "totals", "full", 0.42, 0.52)
    assert a == b == "ncaab|total|8-12pp"


@pytest.mark.parametrize("args", [
    ("ncaaf", "totals", "full", 0.80, 0.50),      # NCAAF big total gaps: model right, not in the table
    ("nba", "totals", "full", 0.70, 0.50),        # NBA main totals: unstable, excluded
    ("ncaab", "spreads", "first_half", 0.70, 0.50),  # segments were never fitted
    ("ncaab", "player_points", "full", 0.70, 0.50),  # props were never fitted
    ("ncaab", "spreads", "full", 0.51, 0.50),     # 0-3 pp: never shrunk
    ("ncaab", "spreads", "full", 1.0, 0.50),      # unusable probability
])
def test_unserved_lines_are_left_alone(args):
    assert gap.live_probability(*args, env=ON) is None


def test_table_is_inside_the_rails():
    assert len(gap.FROZEN_TABLE) == 25
    assert all(cc.K_FLOOR <= k <= 1.0 for k in gap.FROZEN_TABLE.values())
    assert not any(key.startswith("nba|total|") or key.startswith("ncaaf|total|") for key in gap.FROZEN_TABLE)


def test_never_raises_on_junk():
    assert gap.live_probability(None, None, None, "x", object(), env=ON) is None


# ============================================ the hook in live_gameline_join._cell_calibrate (loan, 12-02)
import json  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

from syndicate.features.shared import daily_optimizer as opt  # noqa: E402
from syndicate.features.shared import optimizer_overlay as ov  # noqa: E402

DIST = {"220": 40, "226": 60, "234": 60, "240": 40}  # P(over 229.5) = 0.5


@pytest.fixture()
def _clean_env(monkeypatch, tmp_path):
    for name in list(cc.SWITCHES.values()) + ["SYNDICATE_OPTIMIZER_OVERLAY", gap.SWITCH,
                                               "SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    cc.reset_cache()
    ov.reset_cache()
    yield tmp_path
    cc.reset_cache()
    ov.reset_cache()


def _write_overlay(tmp_path, cell, shrink, stake=None):
    now = datetime.now(timezone.utc)

    def entries(cells):
        return {c: {"factor": f, "w": 0.1, "ci95": [0, 0.2], "games": 80, "dates": 9} for c, f in cells.items()}

    payload = {"source": opt.SOURCE, "version": opt.OPTIMIZER_VERSION,
               "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
               "expires_at": (now + timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "edge_shrink": entries({cell: shrink}), "stake_scale": entries({cell: stake} if stake else {})}
    path = tmp_path / opt.OVERLAY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    ov.reset_cache()


def _priced(market_prob=0.30, sport="nba", market="totals_alt"):
    from syndicate.features.shared.live_gameline_join import _apply_verdict, new_coverage, price_distribution_market

    verdict = price_distribution_market(dist=DIST, line=229.5, side="over", market=market, market_prob=market_prob,
                                        sims=2000, sport=sport, live_cell=(sport, market, "full"))
    row = {"kind": "game", "sport": sport, "market": market, "segment": "full", "side": "over", "line": 229.5,
           "game_state": "live", "quote": {"fair_probability": market_prob, "price": -110},
           "event_id": "e1", "home_team": "H", "away_team": "A", "books": ["pinnacle", "fanduel"],
           "game": {"state": "live", "home_score": 1, "away_score": 0}}
    hit = {"sport": sport, "sims_run": 2000, "game_pk": 7}
    _apply_verdict(row, {}, verdict, hit, new_coverage(), live_projected=verdict.get("model_prob"), sport=sport)
    return row, verdict


def test_hook_off_is_byte_identical_and_on_shrinks_through_the_real_join(_clean_env, monkeypatch):
    off_row, off_v = _priced()
    assert cc.LIVE_PROB_MARKER not in off_row["projection"]
    with monkeypatch.context() as m:  # the pre-hook join: the gap module never answers
        m.setattr(gap, "live_probability", lambda *a, **k: None)
        base_row, base_v = _priced()
    assert off_v == base_v and off_row == base_row  # switch absent = byte-identical to before the hook
    monkeypatch.setenv(gap.SWITCH, "on")
    on_row, on_v = _priced()
    stamp = on_v[cc.LIVE_PROB_MARKER]
    assert stamp["cell"] == "nba|total_alt|12pp+" and stamp["version"] == gap.VERSION
    assert abs(on_v["edge_pp"]) < abs(off_v["edge_pp"])  # off != on: the gap shrink reached the served edge
    assert on_v["model_prob_cell_uncalibrated"] == pytest.approx(off_v["model_prob"])
    assert on_row["projection"][cc.LIVE_PROB_MARKER]["cell"] == "nba|total_alt|12pp+"


def test_hook_stamp_stops_the_optimizer_shrinking_the_same_line_again(_clean_env, monkeypatch):
    """Evaluation's 12-02 condition: a gap-shrunk row must not also take edge_shrink (rank AND stake factor)."""
    off_row, _ = _priced()
    cell = ov.cell_of_row(off_row)
    _write_overlay(_clean_env, cell, shrink=0.6, stake=0.9)
    assert ov.factor_for_row(off_row) == pytest.approx(0.54)  # off: edge_shrink x stake_scale, as today
    assert cc.live_prob_stamp_of(off_row) is None
    monkeypatch.setenv(gap.SWITCH, "on")
    on_row, _ = _priced()
    assert cc.live_prob_stamp_of(on_row) is not None
    assert ov.factor_for_row(on_row) == pytest.approx(0.9)  # on: stake_scale only, never a second shrink


def test_hook_never_stacks_on_847d(_clean_env, monkeypatch):
    """Where #847 (d) acts, the gap module is not consulted: one shrink per line."""
    now = datetime.now(timezone.utc)
    cell = "nba|totals_alt|full|live"
    payload = {"source": cc.SOURCE, "version": cc.VERSION, "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
               "expires_at": (now + timedelta(hours=cc.TTL_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "cells": {cell: {"k": 0.5, "games": 80, "dates": 9, "rows": 900, "post_sd": 0.05}}}
    path = _clean_env / cc.TABLE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv(cc.SWITCHES[cc.USE_LIVE_PROB], "on")
    monkeypatch.setenv(gap.SWITCH, "on")
    cc.reset_cache()
    _, v = _priced()
    assert v[cc.LIVE_PROB_MARKER]["cell"] == cell
    assert v[cc.LIVE_PROB_MARKER].get("version") != gap.VERSION


# ---- soccer live moneyline: its own switch, its own frozen table -------------------------------------------------

SOCCER_ON = {gap.SOCCER_SWITCH: "on"}


def test_soccer_off_by_default_and_independent_of_the_basketball_switch():
    assert gap.live_probability("soccer", "h2h", "full", 0.70, 0.50, env={}) is None
    assert gap.live_probability("soccer", "h2h", "full", 0.70, 0.50, env=ON) is None
    assert gap.live_probability("ncaab", "spreads", "full", 0.70, 0.50, env=SOCCER_ON) is None


def test_soccer_on_shrinks_big_gaps_only():
    p, stamp = gap.live_probability("soccer", "h2h", "full", 0.70, 0.50, env=SOCCER_ON)
    assert stamp["cell"] == "soccer|ml|12pp+" and stamp["k"] == gap.SOCCER_TABLE["soccer|ml|12pp+"]
    assert stamp["version"] == gap.SOCCER_VERSION
    assert math.isclose(p, cc.calibrate(0.70, 0.50, stamp["k"]), rel_tol=1e-12) and 0.50 < p < 0.70
    p, stamp = gap.live_probability("Soccer", "h2h", "full", 0.60, 0.50, env=SOCCER_ON)
    assert stamp["cell"] == "soccer|ml|8-12pp"
    # Under 8 pp, totals, spreads and segments stay raw.
    assert gap.live_probability("soccer", "h2h", "full", 0.55, 0.50, env=SOCCER_ON) is None
    assert gap.live_probability("soccer", "totals", "full", 0.70, 0.50, env=SOCCER_ON) is None
    assert gap.live_probability("soccer", "h2h", "h1", 0.70, 0.50, env=SOCCER_ON) is None


def test_soccer_table_respects_the_rails():
    assert all(0.10 <= k <= 1.0 for k in gap.SOCCER_TABLE.values())
    assert not set(gap.SOCCER_TABLE) & set(gap.FROZEN_TABLE)
