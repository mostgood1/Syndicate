"""A live green only on a price that saw the game state (lane product-optimization-program; Amyn 2026-12-08 "yes to
both", docs/ai_context/unify_greens_design.md Part 1).

Reachability first (`off != on`): the same row through the join with the switch off and in shadow, then the board's
columns and the rail's row fields. Then the rule and the Bet slip's use of it.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import bet_slip
from syndicate.features.shared import layer2_board as l2
from syndicate.features.shared import live_green_fresh_quote as fq
from syndicate.features.shared import live_rail_rows
from syndicate.features.shared.live_gameline_join import attach_live_gamelines, build_live_gameline_index

LANE_AT = datetime(2026, 11, 16, 20, 38, 0, tzinfo=timezone.utc)
HOME, AWAY = "UTEP Miners", "Florida A&M Rattlers"


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    monkeypatch.delenv(fq.FLAG, raising=False)


def _snapshot():
    lane = {"key": "live", "source": "live_resim", "modelHomeWinProb": 0.9, "simsRun": 200,
            "liveStateAsOf": LANE_AT.isoformat(),
            "projection": {"total": 137.2, "homeMargin": 33.0, "totalRunsDist": {"130": 30, "138": 80, "144": 60},
                           "marginDist": {"30": 100, "35": 100}}}
    return {"games": [{"home": HOME, "away": AWAY, "gameLens": [lane]}]}


def _row(quote_at):
    return {"kind": "game", "market": "totals", "segment": "full", "line": 136.5, "sides": ["over", "under"],
            "away_team": AWAY, "home_team": HOME, "age_seconds": 20.0, "updated_at": quote_at.isoformat(),
            "game": {"state": "live", "home_score": 40, "away_score": 30},
            "projection": {"market_fair_prob_over": 0.5}}


def _attach(rows):
    index = build_live_gameline_index(_snapshot(), sources=("live_resim",), sport="ncaab")
    return attach_live_gamelines(rows, index, sport="ncaab", now=LANE_AT + timedelta(seconds=10))


def test_mode_parsing():
    assert fq.mode({}) == "off" and fq.mode({fq.FLAG: "off"}) == "off"
    assert fq.mode({fq.FLAG: "on"}) == "on"
    assert fq.mode({fq.FLAG: "shadow"}) == "shadow" and fq.mode({fq.FLAG: "typo"}) == "shadow"


def test_lead_and_green_ok():
    assert fq.lead_seconds("2026-12-08T00:02:56+00:00", "2026-12-08 00:03:16+00:00") == -20.0
    assert fq.lead_seconds("2026-12-08T00:03:56Z", "2026-12-08 00:03:16+00:00") == 40.0
    assert fq.lead_seconds(None, "2026-12-08T00:00:00Z") is None
    assert fq.green_ok(-20.0) and fq.green_ok(0) and not fq.green_ok(40.0)
    assert not fq.green_ok(None) and not fq.green_ok(float("nan")) and not fq.green_ok("x")


def test_off_stamps_nothing_shadow_stamps_and_counts(monkeypatch):
    fresh, stale = _row(LANE_AT + timedelta(seconds=5)), _row(LANE_AT - timedelta(seconds=25))
    cov = _attach([fresh, stale])
    assert fq.STAMP_KEY not in fresh and fq.STAMP_KEY not in stale and "fresh_quote" not in cov
    monkeypatch.setenv(fq.FLAG, "shadow")
    fresh, stale = _row(LANE_AT + timedelta(seconds=5)), _row(LANE_AT - timedelta(seconds=25))
    cov = _attach([fresh, stale])
    assert fresh[fq.STAMP_KEY] == -5.0 and stale[fq.STAMP_KEY] == 25.0
    assert cov["fresh_quote"]["ncaab"] == {"judged": 2, "stale": 1, "unknown": 0}


def test_stamp_reaches_board_and_rail_fields(monkeypatch):
    monkeypatch.setenv(fq.FLAG, "shadow")
    stale = _row(LANE_AT - timedelta(seconds=25))
    _attach([stale])
    assert "quote_state_lead_s" in live_rail_rows.ROW_FIELDS
    import inspect
    assert "quote_state_lead_s" in inspect.getsource(l2)


def _cand(lead):
    rule = next(r for r in bet_slip.RULES if r.id == "L_ncaaf_totals")
    row = {} if lead is ... else {fq.STAMP_KEY: lead}
    return bet_slip.Candidate(rule=rule, sport="ncaaf", event_id="e", market="totals", segment="full", side="over",
                              line=50.5, p_model=0.70, p_fair=0.55, row=row, quote_age_seconds=10.0)


def test_bet_slip_live_rule(monkeypatch):
    counts: dict = {}
    assert bet_slip._live_rule_passes(_cand(25.0), first=True, counts=counts)  # off: not read
    assert counts == {}
    monkeypatch.setenv(fq.FLAG, "shadow")
    assert bet_slip._live_rule_passes(_cand(25.0), first=True, counts=counts)
    assert counts["fresh_quote_would_drop"] == 1
    monkeypatch.setenv(fq.FLAG, "on")
    assert not bet_slip._live_rule_passes(_cand(25.0), first=True, counts=counts)
    assert not bet_slip._live_rule_passes(_cand(...), first=True, counts=counts)  # unknown is not a pick
    assert bet_slip._live_rule_passes(_cand(-3.0), first=True, counts=counts)
    assert counts["live_price_older_than_state"] == 2


def test_tally_counts_the_score_change_basis_beside_the_fetch_basis():
    from syndicate.features.shared import live_green_fresh_quote as fq

    cov = {}
    fq.tally(cov, "ncaab", 12.0, -30.0)   # stale against the fetch, fresh against the last score change
    fq.tally(cov, "ncaab", 12.0, 4.0)     # stale on both
    fq.tally(cov, "nba", 12.0)            # no score-change time: fetch basis only
    assert cov["fresh_quote"]["ncaab"] == {"judged": 2, "stale": 2, "unknown": 0, "score_judged": 2, "score_stale": 1}
    assert cov["fresh_quote"]["nba"] == {"judged": 1, "stale": 1, "unknown": 0}
