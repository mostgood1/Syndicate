"""College basketball end-game freshness (lane college-basketball-owner, 2026-11-29)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.college_basketball import endgame_freshness as cef

NOW = datetime(2026, 11, 29, 23, 0, 0, tzinfo=timezone.utc)


def _ago(seconds: float) -> str:
    return (NOW - timedelta(seconds=seconds)).isoformat()


@pytest.mark.parametrize("raw,expected", [(None, "on"), ("", "on"), ("on", "on"), ("typo", "on"),
                                          ("shadow", "shadow"), ("off", "off"), ("0", "off"), ("no", "off")])
def test_mode_absent_is_on(raw, expected):
    env = {} if raw is None else {cef.MODE_ENV: raw}
    assert cef.mode(env) == expected


@pytest.mark.parametrize("raw,expected", [(None, 60.0), ("90", 90.0), ("-5", 60.0), ("x", 60.0), ("inf", 60.0)])
def test_max_age_override(raw, expected):
    env = {} if raw is None else {cef.MAX_AGE_ENV: raw}
    assert cef.max_state_age_seconds(env) == expected


def test_clock_table_matches_the_engine_experts():
    from syndicate.features.shared.engine_experts import SPORT_CLOCK
    for sport, spec in cef.SPORT_CLOCK.items():
        assert SPORT_CLOCK[sport] == spec


@pytest.mark.parametrize("sport,period,clock,expected", [
    ("ncaab", 2, 240, "endgame"), ("ncaab", 2, 241, None), ("ncaab", 1, 10, None), ("ncaab", 3, 300, "overtime"),
    ("wncaab", 4, 240, "endgame"), ("wncaab", 4, 241, None), ("wncaab", 5, 200, "overtime"),
    ("nba", 4, 10, None), ("ncaab", None, 10, None), ("ncaab", 2, None, None),
])
def test_phase(sport, period, clock, expected):
    assert cef.phase(sport, period, clock) == expected


def test_stale_endgame_h2h_and_spread_refused_fresh_kept():
    for market in ("h2h", "spreads"):
        v = cef.verdict("ncaab", market, "full", 2, 100, _ago(61), NOW)
        assert v["withheld_reason"] == cef.REASON_STALE and v["priceable"] is False and v["state_age_s"] == 61.0
        assert cef.verdict("ncaab", market, "full", 2, 100, _ago(60), NOW) is None


def test_totals_and_segments_are_never_judged():
    assert cef.verdict("ncaab", "totals", "full", 2, 30, _ago(600), NOW) is None
    assert cef.verdict("ncaab", "h2h", "h2", 2, 30, _ago(600), NOW) is None


def test_before_the_endgame_any_age_is_left_alone():
    assert cef.verdict("ncaab", "h2h", "full", 2, 600, _ago(500), NOW) is None


def test_overtime_spread_always_refused_overtime_h2h_by_age():
    assert cef.verdict("ncaab", "spreads", "full", 3, 300, _ago(1), NOW)["withheld_reason"] == cef.REASON_OT_SPREAD
    assert cef.verdict("ncaab", "h2h", "full", 3, 300, _ago(10), NOW) is None
    assert cef.verdict("ncaab", "h2h", "full", 3, 300, _ago(90), NOW)["withheld_reason"] == cef.REASON_STALE


def test_absent_state_time_refuses_by_name():
    assert cef.verdict("ncaab", "h2h", "full", 2, 30, None, NOW)["withheld_reason"] == cef.REASON_TIME_ABSENT


def test_age_bound_follows_env():
    env = {cef.MAX_AGE_ENV: "120"}
    assert cef.verdict("ncaab", "h2h", "full", 2, 30, _ago(90), NOW, env=env) is None


# ---- through the join: off != shadow != on on the same stale end-game row

HOME, AWAY = "Arkansas St Red Wolves", "Rice Owls"


@pytest.fixture
def join_env(monkeypatch):
    from syndicate.features.shared import live_endgame_freshness as lef
    from syndicate.features.shared import live_gameline_join as join

    for key in (cef.MODE_ENV, cef.MAX_AGE_ENV, lef.MODE_ENV, lef.MAX_AGE_ENV, join.LANE_AGE_GATE_ENV,
                join.MAX_LANE_AGE_ENV):
        monkeypatch.delenv(key, raising=False)
    return join


def _snapshot(*, state_age, period=2, clock=60):
    projection = {"total": 150.0, "homeMargin": 3.0, "totalRunsDist": {"140": 100, "160": 100},
                  "marginDist": {"-2": 100, "8": 100}, "period": period, "clockSeconds": clock}
    lane = {"key": "live", "source": "live_resim", "modelHomeWinProb": 0.9, "simsRun": 200, "projection": projection,
            "liveStateAsOf": _ago(state_age)}
    return {"games": [{"home": HOME, "away": AWAY, "gameLens": [lane]}]}


def _row():
    return {"kind": "game", "market": "h2h", "segment": "full", "line": None, "sides": ["home", "away"],
            "away_team": AWAY, "home_team": HOME, "age_seconds": 5.0, "updated_at": _ago(5),
            "game": {"state": "live", "home_score": 70, "away_score": 66},
            "projection": {"market_fair_prob_over": 0.40}}


def _join(join, snapshot):
    rows = [_row()]
    index = join.build_live_gameline_index(snapshot, sources=("live_resim",), sport="ncaab")
    cov = join.attach_live_gamelines(rows, index, sport="ncaab", now=NOW)
    return rows[0], cov


def _priced(row, cov):
    return row.get("live_gameline", {}).get("priceable") is True and cov["rows_live_gameline_priceable"] == 1


def test_join_off_shadow_on_differ_on_a_stale_endgame_row(join_env, monkeypatch):
    out = {}
    for mode in ("off", "shadow", None):
        if mode is None:
            monkeypatch.delenv(cef.MODE_ENV, raising=False)
        else:
            monkeypatch.setenv(cef.MODE_ENV, mode)
        out[mode] = _join(join_env, _snapshot(state_age=120))
    row, cov = out["off"]
    assert _priced(row, cov) and cov["college_endgame_judged"] == 0
    row, cov = out["shadow"]
    assert _priced(row, cov) and row["live_gameline"] == out["off"][0]["live_gameline"]
    assert cov["college_endgame_would_refuse"] == {cef.REASON_STALE: 1}
    row, cov = out[None]                                   # ABSENT = ON
    assert cov["college_endgame_freshness"] == "on" and not _priced(row, cov)
    assert cov["withheld_by_reason"].get(cef.REASON_STALE) == 1


def test_join_fresh_endgame_and_earlier_stale_rows_are_priced(join_env):
    row, cov = _join(join_env, _snapshot(state_age=30))
    assert _priced(row, cov) and cov["college_endgame_judged"] == 1
    row, cov = _join(join_env, _snapshot(state_age=300, period=2, clock=900))
    assert _priced(row, cov) and cov["college_endgame_judged"] == 0
