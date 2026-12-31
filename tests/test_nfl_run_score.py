"""The ledger's run score for NFL (display only; Amyn 2026-12-30). NFL's live lane keeps its score on `live_state`, which the join ignored."""
from __future__ import annotations

from syndicate.features.shared import live_gameline_join as J

NFL = J.LIVE_LENS_SOURCES_BY_SPORT["nfl"]


def _lane(projection, live_state):
    return [{"source": NFL[0], "ok": True, "modelHomeWinProb": 0.6, "simsRun": 100, "liveStateAsOf": "2026-12-31T01:20:00Z",
             "projection": projection, "live_state": live_state}]


def test_nfl_lane_score_reaches_the_hit_when_the_projection_has_none():
    hit = J.live_gameline_from_lens(_lane({"total": 41.5, "homeMargin": 3.0},
                                          {"period": 2, "clock_seconds": 300, "home_score": 17, "away_score": 10}), sources=NFL)
    assert hit["state_home_score"] == 17 and hit["state_away_score"] == 10
    assert hit["state_period"] is None and hit["state_clock_seconds"] is None   # the hold inputs are untouched


def test_projection_score_wins_and_bad_lane_values_are_ignored():
    hit = J.live_gameline_from_lens(_lane({"homeScore": 62, "awayScore": 48}, {"home_score": 1, "away_score": 2}), sources=NFL)
    assert (hit["state_home_score"], hit["state_away_score"]) == (62, 48)
    hit = J.live_gameline_from_lens(_lane({}, {"home_score": "x", "away_score": True}), sources=NFL)
    assert hit["state_home_score"] is None and hit["state_away_score"] is None
    hit = J.live_gameline_from_lens(_lane({}, {}), sources=NFL)
    assert hit["state_home_score"] is None
