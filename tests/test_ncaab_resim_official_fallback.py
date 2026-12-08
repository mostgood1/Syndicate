"""A play-by-play log ahead of the official score (lane ncaab-resim-official-fallback, 2026-12-06).

Arkansas-Pine Bluff @ Texas A&M had pbp 64-25 against an official 61-25, so `resume_from_summary` refused the game as
`pbp_score_mismatch` and it had no live model. With SYNDICATE_NCAAB_RESIM_OFFICIAL_SCORE_FALLBACK=on the re-sim starts
from the official score (the difference booked to the current period) and says so; absent, nothing changes.
"""
from __future__ import annotations

import pytest

from syndicate.features.ncaab import live_resim as lr
from tests.basketball_pbp_fixtures import Game

STATE_AT = "2026-12-06T22:00:00+00:00"


@pytest.fixture(autouse=True)
def _absent(monkeypatch):
    monkeypatch.delenv(lr.OFFICIAL_SCORE_FALLBACK_ENV, raising=False)


def _game():
    g = Game("ncaab", state="in")
    g.shot(1, "15:00", "home", "h1").shot(1, "14:00", "away", "a1", pts=3).shot(1, "13:00", "home", "h2", pts=3)
    g.foul(1, "12:30", "away", "a2")
    return g


def _summary(home_delta: int, away_delta: int = 0) -> dict:
    summary = _game().summary()
    for comp in summary["header"]["competitions"][0]["competitors"]:
        delta = home_delta if comp.get("homeAway") == "home" else away_delta
        comp["score"] = str(int(comp["score"]) + delta)
    return summary


def _resume(summary, league="ncaab"):
    return lr.resume_from_summary(summary, date="2026-12-06", as_of=STATE_AT, league=league)


def test_the_fixture_agrees_with_itself():
    out = _resume(_summary(0))
    assert out[2].score_source == "official" and (out[2].home_score, out[2].away_score) == (5, 3)


@pytest.mark.parametrize("value", [None, "", "off", "0", "shadow"])
def test_absent_or_anything_but_on_still_refuses(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv(lr.OFFICIAL_SCORE_FALLBACK_ENV, value)
    out = _resume(_summary(-3))            # pbp 5-3, official 2-3: the log is AHEAD of the header
    assert isinstance(out, lr.NcaabResimRefusal)
    assert out.reason == "pbp_score_mismatch" and out.detail == "pbp 5-3 official 2-3"


@pytest.mark.parametrize("league", ["ncaab", "wncaab"])
def test_on_resumes_from_the_official_score(monkeypatch, league):
    monkeypatch.setenv(lr.OFFICIAL_SCORE_FALLBACK_ENV, "on")
    out = _resume(_summary(-3), league)
    assert not isinstance(out, lr.NcaabResimRefusal)
    _state, gs, facts = out
    assert facts.score_source == lr.OFFICIAL_FALLBACK_SOURCE
    assert (facts.home_score, facts.away_score) == (2, 3)
    assert (sum(gs.home_period_pts), sum(gs.away_period_pts)) == (2, 3)
    assert facts.score_changed_at == ""    # unknown change time: the quote-order join keeps its stricter rule


def test_on_also_takes_a_header_far_ahead_of_the_log(monkeypatch):
    monkeypatch.setenv(lr.OFFICIAL_SCORE_FALLBACK_ENV, "yes")
    _state, gs, facts = _resume(_summary(10, 7))
    assert facts.score_source == lr.OFFICIAL_FALLBACK_SOURCE
    assert (facts.home_score, facts.away_score) == (15, 10) == (sum(gs.home_period_pts), sum(gs.away_period_pts))


def test_a_lagging_header_is_unchanged_by_the_switch(monkeypatch):
    monkeypatch.setenv(lr.OFFICIAL_SCORE_FALLBACK_ENV, "on")
    assert _resume(_summary(2))[2].score_source == "pbp_lagging_header"


def test_earlier_periods_are_kept_and_a_negative_period_refuses():
    on = {lr.OFFICIAL_SCORE_FALLBACK_ENV: "on"}
    assert lr._official_score_periods((30, 34), (12, 13), 61, 25, env=on) == ((30, 31), (12, 13))
    assert lr._official_score_periods((30, 2), (12, 13), 25, 25, env=on) is None      # 2nd half would be -7
    assert lr._official_score_periods((30, 34), (12, 13), None, 25, env=on) is None
    assert lr._official_score_periods((30, 34), (12, 13), 61, 25, env={}) is None
