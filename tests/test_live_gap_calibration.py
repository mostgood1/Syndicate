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
