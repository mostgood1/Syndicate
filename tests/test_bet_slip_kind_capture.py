"""Bet slip KIND CAPTURE (`SYNDICATE_BET_SLIP_KIND_CAPTURE`, default off; decision-engine owner 2026-12-10).

The grid marks a book's prop quote stale when a fresher GAME-LINE capture of the same book lands on the game ("not in
draftkings's latest look at this game"). On the fleet 2026-12-10 that turned 8 of 49 NHL slip builds into "no bet".
Reachability first (off != on through `record_round`), then the edges: a prop gone from the book's latest PROPS capture
stays stale, a dead-feed stale stays stale, and nothing outside the slip's own books is touched."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from syndicate.features.shared import bet_slip as bs

NOW = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)
DAY = "2026-12-07"
ON = {"SYNDICATE_BET_SLIP": "on"}
KIND = {**ON, bs.KIND_CAPTURE_ENV: "on"}
OWN_LAG = "not in draftkings's latest look at this game (22m older): the line is no longer quoted there"


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_BET_SLIP", raising=False)
    monkeypatch.delenv(bs.KIND_CAPTURE_ENV, raising=False)
    return tmp_path


def _cell(price, seen, *, stale=False, reason=None, line=0.5):
    c = {"price": price, "line": line, "seen_age_seconds": seen, "stale": stale}
    if reason:
        c["reason"] = reason
    return c


def assists(*, player="Luke Hughes", seen=1806.7, stale=True, reason=OWN_LAG):
    """The 14:12Z shape: DK assists seen 1806.7 s ago, stale for the own-capture lag."""
    return {
        "sport": "nhl", "kind": "prop", "event_id": "n1", "market": "ASSISTS", "segment": "full", "line": 0.5,
        "player_name": player, "home_team": "NYR", "away_team": "NJD", "commence_time": "2026-12-08T00:10:00Z",
        "sides": ["over", "under"], "game": {"state": "pregame"},
        "projection": {"model_prob_over": 0.45, "market_fair_prob_over": 0.38, "projected": 0.6},
        "cells": {"draftkings": {"over": _cell(150, seen, stale=stale, reason=reason),
                                 "under": _cell(-220, seen, stale=stale, reason=reason)}},
    }


def game_line(seen=445.0):
    """DK's game lines on the same event, from a fresher capture."""
    return {
        "sport": "nhl", "kind": "game", "event_id": "n1", "market": "h2h", "segment": "full", "line": None,
        "home_team": "NYR", "away_team": "NJD", "commence_time": "2026-12-08T00:10:00Z", "sides": ["home", "away"],
        "game": {"state": "pregame"},
        "cells": {"draftkings": {"home": _cell(-130, seen, line=None), "away": _cell(110, seen, line=None)}},
    }


def run(grid, env):
    return bs.record_round(grid, sport="nhl", date_str=DAY, now=NOW, env=env)


def slip():
    return json.loads(bs.slip_path("nhl", DAY).read_text())


def test_off_is_no_bet_on_is_the_pick_reachability():
    grid = [assists(), game_line()]
    assert run(grid, ON)["picks"] == 0
    off = slip()
    assert off["not_a_pick"].get("no_current_dk_fanatics_price") == 2
    assert "kind_capture_cells_cleared" not in off["not_a_pick"]
    out = run(grid, KIND)
    on = slip()
    assert out["picks"] == 1 and on["picks"][0]["book"] == "draftkings" and on["picks"][0]["price"] == 150
    assert on["not_a_pick"]["kind_capture_cells_cleared"] == 2


def test_switch_values():
    for v in ("1", "on", "true", "yes", "ON"):
        assert bs._switch_on(bs.KIND_CAPTURE_ENV, {bs.KIND_CAPTURE_ENV: v})
    for v in ("", "0", "off", "shadow"):
        assert not bs._switch_on(bs.KIND_CAPTURE_ENV, {bs.KIND_CAPTURE_ENV: v})
    assert not bs._switch_on(bs.KIND_CAPTURE_ENV, {})


def test_a_prop_gone_from_the_latest_props_capture_stays_stale():
    """Another DK prop on the game was seen 445 s ago, so this one really left the book's props feed."""
    fresh_prop = assists(player="Jack Hughes", seen=445.0, stale=False, reason=None)
    rows, cleared = bs.restale_by_kind([assists(), fresh_prop, game_line()], ["draftkings"])
    assert cleared == 0
    assert rows[0]["cells"]["draftkings"]["over"]["stale"] is True


def test_dead_feed_and_missing_reason_stay_stale():
    dead = assists(reason="draftkings's whole feed is 2h 5m behind the latest look at this game")
    no_reason = assists(reason=None)
    for row in (dead, no_reason):
        rows, cleared = bs.restale_by_kind([row, game_line()], ["draftkings"])
        assert cleared == 0 and rows[0]["cells"]["draftkings"]["over"]["stale"] is True


def test_input_rows_are_not_mutated_and_untouched_rows_pass_through():
    a, g = assists(), game_line()
    rows, cleared = bs.restale_by_kind([a, g], ["draftkings"])
    assert cleared == 2
    assert a["cells"]["draftkings"]["over"]["stale"] is True  # the grid's own row is unchanged
    assert rows[0]["cells"]["draftkings"]["over"] == {**a["cells"]["draftkings"]["over"], "stale": False,
                                                      "stale_cleared": "kind_capture"}
    assert rows[1] is g


def test_only_the_slips_own_books_are_cleared():
    row = assists()
    row["cells"]["betmgm"] = {"over": _cell(160, 1806.7, stale=True, reason=OWN_LAG.replace("draftkings", "betmgm"))}
    rows, cleared = bs.restale_by_kind([row, game_line()], ["draftkings", "fanatics"])
    assert cleared == 2 and rows[0]["cells"]["betmgm"]["over"]["stale"] is True


def test_the_one_hour_seen_cap_still_applies():
    old = assists(seen=4000.0)
    old_mate = assists(player="Jack Hughes", seen=3900.0)
    run([old, old_mate, game_line()], KIND)
    assert slip()["picks"] == []
