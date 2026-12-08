"""NBA winning-margin bucket rows (lane nba-live-projection, 2026-12-08).

Pins: off unless set; ten rows per pregame game in execution's shape; the buckets of both clubs plus the far tails sum
to 1; the favourite's buckets lean its way; a started game or one with no main spread gets none; the edge is withheld."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import nba_winning_margin_rows as wm

NOW = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)
TIP = "2026-12-09T00:30:00Z"


def _spread(line=6.0, fair=0.5, start=TIP, event="ev1"):
    return {"kind": "game", "sport": "nba", "event_id": event, "market": "spreads", "segment": "full", "line": line,
            "home_team": "Cleveland Cavaliers", "away_team": "Orlando Magic", "commence_time": start,
            "projection": {"market_fair_prob_over": fair}}


def test_switch():
    assert wm.enabled({}) is False and wm.enabled({wm.ENV: "off"}) is False
    assert wm.enabled({wm.ENV: "on"}) is True


def test_ten_rows_in_executions_shape():
    grid = [_spread()]
    tally = wm.add_winning_margin_rows(grid, now=NOW)
    rows = [r for r in grid if r.get("market") == wm.MARKET]
    assert tally == {"rows": 10} and len(rows) == 10
    for r in rows:
        assert r["kind"] == "game" and r["segment"] == "full" and r["line"] is None and r["sides"] == ["yes", "no"]
        assert r["team"] in ("Cleveland Cavaliers", "Orlando Magic") and r["event_id"] == "ev1"
        assert r["projection"]["edge_vs_market_pct"] is None and r["projection"]["edge_unavailable_reason"]
        assert 0.0 < r["projection"]["model_prob"] < 1.0
    assert {(r["margin_lo"], r["margin_hi"]) for r in rows} == set(wm.BUCKETS)


def test_buckets_cover_every_outcome():
    for mu in (-12.0, 0.0, 4.5):
        total = sum(wm.bucket_prob(m, lo, hi) for m in (mu, -mu) for lo, hi in wm.BUCKETS)
        assert total == pytest.approx(1.0, abs=1e-9)


def test_mean_from_the_spread_and_the_favourite_leans():
    assert wm.home_margin_mean(6.0, 0.5) == pytest.approx(6.0)
    assert wm.home_margin_mean(6.0, 0.6) > 6.0
    grid = [_spread(line=8.0)]
    wm.add_winning_margin_rows(grid, now=NOW)
    p = {(r["team"], r["margin_lo"]): r["projection"]["model_prob"] for r in grid if r.get("market") == wm.MARKET}
    assert p[("Cleveland Cavaliers", 6)] > p[("Orlando Magic", 6)]
    assert p[("Cleveland Cavaliers", 21)] > p[("Orlando Magic", 21)]


def test_started_or_no_spread_gets_nothing():
    grid = [_spread(start="2026-12-08T17:00:00Z")]
    assert wm.add_winning_margin_rows(grid, now=NOW) == {"started": 1} and len(grid) == 1
    grid = [dict(_spread(), projection={})]
    assert wm.add_winning_margin_rows(grid, now=NOW) == {"no_main_spread": 1} and len(grid) == 1


def test_rerun_does_not_duplicate():
    grid = [_spread()]
    wm.add_winning_margin_rows(grid, now=NOW)
    wm.add_winning_margin_rows(grid, now=NOW)
    assert sum(1 for r in grid if r.get("market") == wm.MARKET) == 10
