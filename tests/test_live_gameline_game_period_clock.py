"""Ledger rows carry `game_period` / `game_clock_seconds` from the same state read as the score (NFL included); logged only."""
from __future__ import annotations

from syndicate.features.shared import live_gameline_join as lgj


def _lens(projection=None, live_state=None):
    lens = {"source": "live_resim", "key": "live", "modelHomeWinProb": 0.55, "projection": projection or {}}
    if live_state is not None:
        lens["live_state"] = live_state
    return [lens]


def test_nfl_style_lane_state_reaches_game_fields_but_not_the_endgame_fields():
    hit = lgj.live_gameline_from_lens(_lens(live_state={"period": 4, "clock_seconds": 95.0, "home_score": 20, "away_score": 17}),
                                      sources=("live_resim",))
    assert hit["game_period"] == 4 and hit["game_clock_seconds"] == 95.0
    assert hit["state_period"] is None and hit["state_clock_seconds"] is None  # the endgame holds still see what they saw


def test_projection_state_wins_and_both_agree_for_ncaab_style_lanes():
    hit = lgj.live_gameline_from_lens(_lens(projection={"period": 2, "clockSeconds": 300.0}, live_state={"period": 1, "clock_seconds": 9.0}),
                                      sources=("live_resim",))
    assert (hit["game_period"], hit["game_clock_seconds"]) == (2, 300.0) == (hit["state_period"], hit["state_clock_seconds"])


def test_missing_or_junk_is_none():
    hit = lgj.live_gameline_from_lens(_lens(live_state={"period": "x", "clock_seconds": None}), sources=("live_resim",))
    assert hit["game_period"] is None and hit["game_clock_seconds"] is None
    assert lgj.live_gameline_from_lens(_lens(), sources=("live_resim",))["game_period"] is None


def test_the_ledger_record_carries_them():
    from syndicate.features.shared.live_gameline_ledger import build_records
    from tests.test_live_model_behind_score import _attach, _row

    rows = [_row()]
    _attach(rows)
    rec = next(r for r in build_records(rows, sport="ncaab", date_str="2026-11-16") if r.get("market") == "totals")
    assert (rec["game_period"], rec["game_clock_seconds"]) == (rec["state_period"], rec["state_clock_seconds"]) == (2, 95)
