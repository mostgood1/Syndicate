"""Game clock stamped on saved live quotes: default off, record-only, never raises."""
import copy
import time

import pytest

from syndicate.features.shared import quote_game_clock as q


@pytest.fixture()
def root(tmp_path, monkeypatch):
    from syndicate.features.shared import refresh_state_store as rss

    monkeypatch.setattr(rss, "data_root", lambda: tmp_path)
    return tmp_path


def _rows():
    return [
        {"kind": "game", "home_team": "Denver Broncos", "away_team": "Buffalo Bills", "market": "totals", "line": 18.5, "price": -105},
        {"kind": "game", "home_team": "Kansas City Chiefs", "away_team": "Las Vegas Raiders", "market": "totals", "line": 40.5, "price": -110},
        {"kind": "prop", "home_team": "Denver Broncos", "away_team": "Buffalo Bills", "market": "player_pass_yds", "line": 250.5, "price": -115},
    ]


NFL = [{"home_abbr": "DEN", "away_abbr": "BUF", "period": 2, "clock": "4:35", "home_pts": 10, "away_pts": 7, "in_progress": True, "final": False},
       {"home_abbr": "KC", "away_abbr": "LV", "period": 1, "clock": "15:00", "home_pts": 0, "away_pts": 0, "in_progress": False, "final": False}]


def test_off_by_default_does_nothing(root, monkeypatch):
    monkeypatch.delenv("SYNDICATE_QUOTE_GAME_CLOCK", raising=False)
    assert q.record_states("nfl", NFL) == 0
    assert not (root / "live").exists()
    rows = _rows()
    assert q.stamp_rows("nfl", rows) == 0
    assert all("game_state" not in r for r in rows)


def test_on_differs_from_off_and_only_live_game_rows(root, monkeypatch):
    monkeypatch.setenv("SYNDICATE_QUOTE_GAME_CLOCK", "1")
    assert q.record_states("nfl", NFL) == 2
    rows = _rows()
    before = copy.deepcopy(rows)
    assert q.stamp_rows("nfl", rows) == 1
    gs = rows[0]["game_state"]
    assert (gs["p"], gs["c"], gs["h"], gs["a"]) == (2, 275.0, 10, 7)
    assert abs(gs["r"] - time.time()) < 5
    assert "game_state" not in rows[1]   # not in progress
    assert "game_state" not in rows[2]   # not a game row
    for r, b in zip(rows, before):       # nothing else in a row changed
        assert {k: v for k, v in r.items() if k != "game_state"} == b


def test_stale_state_is_not_stamped(root, monkeypatch):
    monkeypatch.setenv("SYNDICATE_QUOTE_GAME_CLOCK", "1")
    q.record_states("nfl", NFL, read_at=1000.0)
    rows = _rows()
    assert q.stamp_rows("nfl", rows, now=1000.0 + q.MAX_AGE_SECONDS + 1) == 0
    assert q.stamp_rows("nfl", rows, now=1000.0 + 30) == 1


def test_nba_names_and_clock_formats(root, monkeypatch):
    monkeypatch.setenv("SYNDICATE_QUOTE_GAME_CLOCK", "1")
    q.record_states("nba", [{"home": "GS", "away": "LAL", "period": 3, "clock": "PT05M10.00S", "home_pts": 80, "away_pts": 77, "in_progress": True}])
    rows = [{"kind": "game", "home_team": "Golden State Warriors", "away_team": "Los Angeles Lakers"}]
    assert q.stamp_rows("nba", rows) == 1
    assert rows[0]["game_state"]["c"] == 310.0 and rows[0]["game_state"]["p"] == 3
    assert q.stamp_rows("mlb", rows) == 0


def test_never_raises(root, monkeypatch):
    monkeypatch.setenv("SYNDICATE_QUOTE_GAME_CLOCK", "1")
    assert q.record_states("nfl", None) == 0
    assert q.record_states("nfl", [None, 3, {"home_abbr": "DEN"}]) == 0
    assert q.stamp_rows("nfl", [None, {"kind": "game"}, 5]) == 0
    (root / "live").mkdir(exist_ok=True)
    (root / "live" / "game_clock_nfl.json").write_text("not json")
    assert q.stamp_rows("nfl", _rows()) == 0


def test_web_request_never_writes(root, monkeypatch):
    from flask import Flask

    monkeypatch.setenv("SYNDICATE_QUOTE_GAME_CLOCK", "1")
    with Flask(__name__).test_request_context("/"):
        assert q.record_states("nfl", NFL) == 0
    assert not (root / "live").exists()
