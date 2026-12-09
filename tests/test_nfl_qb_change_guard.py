"""NFL QB-change edge guard: absent == today, on withholds pregame full-game h2h/spreads edges on flagged games."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone

import pytest

from syndicate.features.nfl import qb_change_guard as G

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
KICK = "2026-12-14T18:00:00Z"


def _row(market="h2h", home="Kansas City Chiefs", away="Buffalo Bills", edge=4.5, segment="full", start=KICK):
    return {"sport": "nfl", "kind": "game", "market": market, "segment": segment, "home_team": home,
            "away_team": away, "commence_time": start,
            "projection": {"model_prob_over": 0.6, "edge_vs_market_pct": edge}}


def _doc(x, home="KC", away="BUF", captured="2026-12-14T14:30:00+00:00", kickoff=KICK):
    return {"captures": [{"captured_at": captured, "games": [
        {"home": home, "away": away, "kickoff": kickoff, "x": x}]}]}


def _flags(doc):
    return G.flags_from_capture_doc(doc)


@pytest.fixture(autouse=True)
def _clear(monkeypatch):
    monkeypatch.delenv(G.ENV, raising=False)


@pytest.mark.parametrize("value", [None, "", "off", "yes", "1", "shadow"])
def test_absent_or_unknown_is_off_and_touches_nothing(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv(G.ENV, value)
    grid = [_row(), _row("spreads")]
    before = copy.deepcopy(grid)
    assert G.apply_qb_change_edge_guard(grid, now=NOW, flags=_flags(_doc(-1))) == {"qb_change_guard": "off"}
    assert grid == before


def test_on_withholds_flagged_pregame_h2h_and_spreads(monkeypatch):
    monkeypatch.setenv(G.ENV, "on")
    grid = [_row(), _row("spreads", edge=-3.0)]
    off = copy.deepcopy(grid)
    counts = G.apply_qb_change_edge_guard(grid, now=NOW, flags=_flags(_doc(-1)))
    assert grid != off  # reachability: on != off
    assert counts["qb_guard_withheld"] == 2
    for row, edge in zip(grid, (4.5, -3.0)):
        p = row["projection"]
        assert p["edge_vs_market_pct"] is None
        assert p["edge_unavailable_reason"] == G.REASON
        assert p["qb_change_guard"]["withheld_edge_pct"] == edge
        assert p["model_prob_over"] == 0.6  # the probability stays visible


@pytest.mark.parametrize("row", [
    _row(market="totals"), _row(segment="h1"), _row(start="2026-12-14T14:00:00Z"),  # live
    {**_row(), "kind": "prop"}, _row(edge=None),
])
def test_on_leaves_non_candidates_alone(monkeypatch, row):
    monkeypatch.setenv(G.ENV, "on")
    before = copy.deepcopy(row)
    G.apply_qb_change_edge_guard([row], now=NOW, flags=_flags(_doc(1)))
    assert row == before


def test_unflagged_unknown_and_missing_capture_withhold_nothing(monkeypatch):
    monkeypatch.setenv(G.ENV, "on")
    for flags, key in ((_flags(_doc(0)), None), (_flags(_doc(None)), "qb_guard_unknown"), ({}, "qb_guard_no_capture")):
        grid = [_row()]
        before = copy.deepcopy(grid)
        counts = G.apply_qb_change_edge_guard(grid, now=NOW, flags=flags)
        assert grid == before
        assert counts["qb_guard_withheld"] == 0
        if key:
            assert counts[key] == 1


def test_last_capture_before_kickoff_wins_and_post_kickoff_ignored():
    doc = {"captures": [
        {"captured_at": "2026-12-14T12:00:00+00:00", "games": [{"home": "KC", "away": "BUF", "kickoff": KICK, "x": 0}]},
        {"captured_at": "2026-12-14T17:30:00+00:00", "games": [{"home": "KC", "away": "BUF", "kickoff": KICK, "x": -1}]},
        {"captured_at": "2026-12-14T18:30:00+00:00", "games": [{"home": "KC", "away": "BUF", "kickoff": KICK, "x": 0}]},
    ]}
    flags = _flags(doc)
    assert flags[("kansas city chiefs", "buffalo bills")]["x"] == -1


def test_load_flags_reads_the_day_file(tmp_path, monkeypatch):
    monkeypatch.setenv(G.ENV, "on")
    (tmp_path / "qb_status_2026-12-14.json").write_text(json.dumps(_doc(1)), encoding="utf-8")
    grid = [_row()]
    counts = G.apply_qb_change_edge_guard(grid, now=NOW, data_path=lambda name: tmp_path / name)
    assert counts["qb_guard_withheld"] == 1
    assert grid[0]["projection"]["qb_change_guard"]["x"] == 1


def test_failure_mid_slate_leaves_grid_unchanged(monkeypatch):
    monkeypatch.setenv(G.ENV, "on")
    bad = _row(home="Buffalo Bills", away="Kansas City Chiefs")
    grid = [_row(), bad]
    before = copy.deepcopy(grid)
    flags = {**_flags(_doc(-1)), ("buffalo bills", "kansas city chiefs"): {"x": "not-an-int", "captured_at": NOW}}
    with pytest.raises(ValueError):
        G.apply_qb_change_edge_guard(grid, now=NOW, flags=flags)
    assert grid == before
