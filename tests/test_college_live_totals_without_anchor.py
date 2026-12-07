"""A live college game with no margin anchor publishes its TOTALS (lane college-live-totals-without-anchor, 2026-12-07).

`no_margin_anchor` refused the whole game, totals included, though totals never use the anchor. With
SYNDICATE_COLLEGE_LIVE_TOTALS_WITHOUT_ANCHOR=on the game is simmed and its lane carries totals only: no win probability,
no margin histogram, `marginWithheld` naming why, and the join refuses each h2h / spread row by name. Absent = off.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from syndicate.features.ncaab import live_resim as lr
from syndicate.features.shared.live_gameline_join import (
    REASON_MARGIN_WITHHELD,
    attach_live_gamelines,
    build_live_gameline_index,
    lens_sources_for_sport,
    live_gameline_from_lens,
)
from tests.test_ncaab_live_resim_player_exit import _lane, _summary, tick  # noqa: F401 -- the fixture

STATE_AT = "2026-12-06T18:00:00+00:00"
AWAY, HOME = "Army Black Knights", "Duke Blue Devils"
QUOTE_AT = "2026-12-06 18:00:30+00:00"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SYNDICATE_LIVE_GAMELINE_LANE_AGE_GATE", "off")
    monkeypatch.setenv("SYNDICATE_COLLEGE_ENDGAME_FRESHNESS", "off")
    monkeypatch.setenv("SYNDICATE_LIVE_MODEL_BEHIND_SCORE_GUARD", "off")  # the test rows carry no score
    monkeypatch.delenv(lr.TOTALS_WITHOUT_ANCHOR_ENV, raising=False)


def _result():
    def simulate(rng, gs, i=[0]):
        i[0] += 1
        return {}, {}, [40, 40], [40, 30 if i[0] % 20 else 45]
    return lr.resim_live_game({}, None, sims=200, simulate=simulate)


REFUSAL = lr.NcaabResimRefusal("no_margin_anchor", "no closing full-game spread in the quote log")


def _snapshot(result):
    facts = lr.ResumeFacts("401", "10", "20", 70, 58, 2, 120.0, "home", 400, STATE_AT)
    return {"games": [lr._lane_row("401", {"home": HOME, "away": AWAY, "source": "odds"}, facts, result)]}


def _rows():
    base = {"kind": "game", "segment": "full", "away_team": AWAY, "home_team": HOME, "age_seconds": 30.0,
            "updated_at": QUOTE_AT, "game": {"state": "live"}}
    proj = {"market_fair_prob_over": 0.5, "basis": "ncaab_team_model"}
    return [{**base, "market": "h2h", "projection": dict(proj)},
            {**base, "market": "spreads", "line": -5.5, "projection": dict(proj)},
            {**base, "market": "totals", "line": 155.5, "projection": dict(proj)}]


@pytest.mark.parametrize("value", [None, "", "off", "shadow"])
def test_switch_reads_only_an_explicit_on(value):
    assert lr.totals_without_anchor_enabled({} if value is None else {lr.TOTALS_WITHOUT_ANCHOR_ENV: value}) is False
    assert lr.totals_without_anchor_enabled({lr.TOTALS_WITHOUT_ANCHOR_ENV: "on"}) is True


def test_the_lane_keeps_totals_and_withholds_every_margin_number():
    raw = _result()
    lane = _snapshot(lr.withhold_margins(raw, REFUSAL))["games"][0]["gameLens"][0]
    assert lane["source"] == lr.LIVE_RESIM_LENS_SOURCE and lane["modelHomeWinProb"] is None
    assert lane["marginWithheld"] == "no_margin_anchor" and lane["rawModelHomeWinProb"] == raw["home_win_prob"]
    proj = lane["projection"]
    assert proj["marginDist"] == {} and proj["homeMargin"] is None and proj["rawHomeMargin"] == raw["home_margin_mean"]
    assert proj["totalRunsDist"] == raw["total_dist"] and proj["total"] == raw["total_mean"]


def test_the_join_accepts_the_lane_only_with_the_flag():
    lane = _snapshot(lr.withhold_margins(_result(), REFUSAL))["games"][0]["gameLens"][0]
    hit = live_gameline_from_lens([lane], sources=lens_sources_for_sport("ncaab"))
    assert hit["home_win_prob"] is None and hit["margin_withheld"] is True and hit["margin_dist"] == {}
    assert hit["total_runs_dist"]
    unflagged = {k: v for k, v in lane.items() if k != "marginWithheld"}
    assert live_gameline_from_lens([unflagged], sources=lens_sources_for_sport("ncaab")) is None


@pytest.mark.parametrize("sport", ["ncaab", "wncaab"])
def test_through_the_join_totals_price_and_margin_rows_are_refused_by_name(sport):
    snap = _snapshot(lr.withhold_margins(_result(), REFUSAL))
    index = build_live_gameline_index(snap, sources=lens_sources_for_sport(sport), sport=sport)
    rows = _rows()
    coverage = attach_live_gamelines(rows, index, sport=sport)
    assert coverage["withheld_by_reason"].get(REASON_MARGIN_WITHHELD) == 2
    h2h, spread, total = rows
    for row in (h2h, spread):
        assert row["live_gameline"]["withheld_reason"] == REASON_MARGIN_WITHHELD and row["live_gameline"].get("edge_pp") is None
    assert total["live_gameline"]["model_prob"] is not None


def test_an_anchored_lane_is_unchanged():
    snap = _snapshot(_result())
    index = build_live_gameline_index(snap, sources=lens_sources_for_sport("ncaab"), sport="ncaab")
    coverage = attach_live_gamelines(_rows(), index, sport="ncaab")
    assert REASON_MARGIN_WITHHELD not in (coverage.get("withheld_by_reason") or {})


@pytest.fixture
def no_anchor(monkeypatch):
    monkeypatch.setenv("SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR", "1")
    monkeypatch.setattr(lr, "_anchor_sources", lambda league, date: ({}, {"0": (4.0, "")}))
    lr._ANCHOR_CACHE.clear()


def test_tick_absent_refuses_the_whole_game(tick, no_anchor):
    snap, resimmed, _ = tick({"0": _summary()}, gs=SimpleNamespace(home_player_fouls={}, away_player_fouls={}))
    assert _lane(snap["games"][0])["liveResimRefusal"] == "no_margin_anchor" and resimmed == []


def test_tick_on_sims_and_publishes_totals_only(tick, no_anchor, monkeypatch):
    monkeypatch.setenv(lr.TOTALS_WITHOUT_ANCHOR_ENV, "on")
    snap, resimmed, _ = tick({"0": _summary()}, gs=SimpleNamespace(home_player_fouls={}, away_player_fouls={}))
    lane = _lane(snap["games"][0])
    assert resimmed == ["x"] and lane["source"] == lr.LIVE_RESIM_LENS_SOURCE
    assert lane["modelHomeWinProb"] is None and lane["marginWithheld"] == "no_margin_anchor"
    assert snap["counts"]["totals_only"] == 1 and snap["refusalsByReason"] == {}
