"""NCAAF live join: the REVERSED-PAIR fallback (`SYNDICATE_NCAAF_LIVE_REVERSED_PAIR`, default off; football owner).

Measured 2026-12-16 on the fleet: South Alabama vs Fresno State was listed by the odds feed with South Alabama at home
and by ESPN (the live re-sim's naming) with Fresno State at home. PR 289 attached the live game block, but every
full-game row was still withheld `no_live_gameline_projection` while the lane sat in the index under ESPN's pair.

These pin: off == today (a named miss); on, the reversed lane joins with the win probability and every margin flipped
into the row's orientation and the totals untouched; an exact or alias hit is never replaced; no other sport flips.
"""
from __future__ import annotations

import pytest

from syndicate.features.shared import live_gameline_join as lgj
from tests import test_live_gameline_team_alias as ta

AWAY, HOME = ta.ODDS_AWAY, ta.ODDS_HOME  # the book's orientation


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv(lgj.NCAAF_REVERSED_PAIR_ENV, raising=False)


def test_switch_reads_absent_off_and_only_ncaaf():
    assert lgj.ncaaf_reversed_pair_enabled("ncaaf", {}) is False
    for v in ("1", "on", "true", "YES"):
        assert lgj.ncaaf_reversed_pair_enabled("ncaaf", {lgj.NCAAF_REVERSED_PAIR_ENV: v}) is True
    for sport in ("nfl", "ncaab", "nba", "mlb", None):
        assert lgj.ncaaf_reversed_pair_enabled(sport, {lgj.NCAAF_REVERSED_PAIR_ENV: "1"}) is False


def test_reversed_projection_flips_orientation_and_keeps_totals():
    hit = {"home_win_prob": 0.8, "pregame_home_win_prob": 0.6, "home_margin": 7.5, "total_mean": 50.0,
           "margin_dist": {"-3": 2, "7": 5, "10": 1}, "margin_dist_raw": {"7": 1}, "total_runs_dist": {"50": 3},
           "state_home_score": 7, "state_away_score": 0, "analytic_markets": {"spread": {"line": -3.5}}}
    out = lgj.reversed_projection(hit)
    assert out["home_win_prob"] == pytest.approx(0.2) and out["pregame_home_win_prob"] == pytest.approx(0.4)
    assert out["home_margin"] == -7.5 and out["total_mean"] == 50.0
    assert out["margin_dist"] == {"3": 2, "-7": 5, "-10": 1} and out["margin_dist_raw"] == {"-7": 1}
    assert out["total_runs_dist"] == {"50": 3}
    assert (out["state_home_score"], out["state_away_score"]) == (0, 7)
    assert out["analytic_markets"] == {} and out["orientation"] == "reversed"
    assert hit["home_win_prob"] == 0.8  # the index's own copy is untouched


def test_resolve_off_misses_on_flips(monkeypatch):
    index = ta._index(ta._game(HOME, AWAY, "g"))  # the lane under the REVERSED pair, lens home win 0.6
    hit, why = ta._resolve(index, AWAY, HOME)
    assert hit is None and why == lgj.NO_CANDIDATES
    monkeypatch.setenv(lgj.NCAAF_REVERSED_PAIR_ENV, "1")
    hit, why = ta._resolve(index, AWAY, HOME)
    assert why == lgj.REVERSED_PAIR_HIT and hit["game_pk"] == "g"
    assert hit["home_win_prob"] == pytest.approx(0.4) and hit["home_margin"] == -3.0


def test_an_exact_hit_is_never_replaced(monkeypatch):
    monkeypatch.setenv(lgj.NCAAF_REVERSED_PAIR_ENV, "1")
    index = ta._index(ta._game(HOME, AWAY, "rev"), ta._game(AWAY, HOME, "exact"))
    hit, why = ta._resolve(index, AWAY, HOME)
    assert hit["game_pk"] == "exact" and why == lgj.SINGLE and "orientation" not in hit


def test_no_other_sport_flips(monkeypatch):
    monkeypatch.setenv(lgj.NCAAF_REVERSED_PAIR_ENV, "1")
    index = lgj.build_live_gameline_index({"games": [ta._game(HOME, AWAY, "g")]}, sport="ncaab",
                                          sources=("live_resim",))
    hit, why = lgj.resolve_live_gameline(index, (lgj._norm_team(AWAY), lgj._norm_team(HOME)), sport="ncaab",
                                         row_teams=(AWAY, HOME))
    assert hit is None and why == lgj.NO_CANDIDATES


def test_through_the_boards_attach_off_is_todays_miss_on_joins(monkeypatch):
    """The real producer and the board's own attach: the lens published HOME@AWAY, the book lists AWAY@HOME."""
    off = ta._grid(AWAY, HOME)
    cov_off = ta._attach(monkeypatch, ta._snapshot(monkeypatch, HOME, AWAY), off)
    assert cov_off["withheld_by_reason"].get(lgj.REASON_NO_LIVE_PROJECTION) == 3
    assert cov_off["rows_live_gameline_projected"] == 0 and "rows_joined_by_reversed_pair" not in cov_off

    monkeypatch.setenv(lgj.NCAAF_REVERSED_PAIR_ENV, "1")
    on = ta._grid(AWAY, HOME)
    cov_on = ta._attach(monkeypatch, ta._snapshot(monkeypatch, HOME, AWAY), on)
    assert lgj.REASON_NO_LIVE_PROJECTION not in cov_on["withheld_by_reason"]
    assert cov_on["rows_live_gameline_projected"] > 0
    assert cov_on["rows_joined_by_reversed_pair"] == 6  # 3 full-game + 3 segment display lookups

    # Against the same lens joined in its own orientation (the book listing HOME@AWAY): the moneyline is the mirror.
    same = ta._grid(HOME, AWAY)
    ta._attach(monkeypatch, ta._snapshot(monkeypatch, HOME, AWAY), same)
    p_on, p_same = on[2]["live_gameline"]["model_prob"], same[2]["live_gameline"]["model_prob"]
    assert p_on is not None and p_same is not None and p_on == pytest.approx(1.0 - p_same)
