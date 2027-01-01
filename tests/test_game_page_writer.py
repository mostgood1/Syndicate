"""The board writer (scripts/write_slate_board.py) with the game page's extras. Kept apart from test_game_page.py because the writer is loaded on its own (a hash-checked script), not in the page bundle."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game_page_fixtures as F  # noqa: E402,F401
from syndicate.features.shared import game_page as gp  # noqa: E402,F401


def test_slate_board_writer_carries_tv_situation_and_plays():
    import importlib.util

    spec = importlib.util.spec_from_file_location("wsb", Path(__file__).resolve().parents[1] / "scripts" / "write_slate_board.py")
    wsb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wsb)
    event = {"id": "9", "date": "2026-12-31T22:00:00Z", "status": {"period": 1, "displayClock": "4:56", "type": {"state": "in", "shortDetail": "Q1 4:56"}},
             "competitions": [{"broadcasts": [{"names": ["ESPN"]}], "situation": {"possession": "158", "downDistanceText": "1st & 10 at the 50", "isRedZone": False},
                               "competitors": [{"homeAway": "home", "score": "3", "team": {"id": "158", "displayName": "Nebraska Cornhuskers"}},
                                               {"homeAway": "away", "score": "7", "team": {"id": "57", "displayName": "Florida Gators"}}]}]}
    calls = []

    def fetch(url):
        calls.append(url)
        if "summary" in url:
            return {"plays": [{"text": "TD", "scoringPlay": True, "awayScore": 7, "homeScore": 0, "period": {"number": 1}, "clock": {"displayValue": "9:00"}, "type": {"text": "Touchdown"}}]}
        return {"events": [event]}

    games = wsb.espn_games(["football/college-football"], ["20261231"], fetch)
    assert games[0]["tv"] == ["ESPN"] and games[0]["situation"]["possession_team"] == "Nebraska Cornhuskers"
    assert wsb.add_plays(games, fetch) == 1 and games[0]["plays"][0]["scoring"] is True
    assert any("summary?event=9" in u for u in calls)


def test_board_is_written_before_extras_and_extras_never_break_it(tmp_path):
    import importlib.util, json, time
    spec = importlib.util.spec_from_file_location("wsb2", "scripts/write_slate_board.py"); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
    sb = {"events": []}
    calls = {"n": 0}

    def fetch(url, timeout=None):
        calls["n"] += 1
        if "standings" in url or "news" in url or "summary" in url:
            raise OSError("espn down")
        return sb
    done = w.one_pass(tmp_path, ["nba"], now=time.time(), fetch=fetch)
    assert "nba" in done and (tmp_path / "scenario" / "slate_board_nba.json").exists()
    # a parser blowing up inside an extra is skipped, the board file stays
    rows = [{"id": "1", "state": "in", "espn_path": "basketball/nba", "home_id": "1", "away_id": "2"}]
    assert w.enrich(rows, lambda url, timeout=None: (_ for _ in ()).throw(ValueError("bad json"))) is False
    # budget spent: no further calls
    n0 = calls["n"]
    assert w.enrich(rows, fetch, budget_s=0) is False and calls["n"] == n0


def test_every_feed_timing_out_keeps_all_boards_on_time_and_cools_down(tmp_path):
    import importlib.util, json, time
    spec = importlib.util.spec_from_file_location("wsb3", "scripts/write_slate_board.py"); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
    import types
    w.time = types.SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic, time=time.time)   # the existing 0.6 s spacing between scoreboard calls is not under test
    w.EXTRA_BUDGET_S = 1.0
    ev = {"events": [{"id": "9", "date": "2027-01-01T00:00Z", "status": {"type": {"state": "in", "shortDetail": "Q1"}, "period": 1, "displayClock": "5:00"},
                      "competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "1", "displayName": "H", "abbreviation": "H"}, "score": "1"},
                                                         {"homeAway": "away", "team": {"id": "2", "displayName": "A", "abbreviation": "A"}, "score": "2"}]}]}]}
    seen = {"extras": 0}

    def fetch(url, timeout=None):
        if "scoreboard" in url:
            return ev
        seen["extras"] += 1
        time.sleep(0.3)
        raise TimeoutError("espn slow")
    sports = ["nba", "nhl", "ncaaf", "nfl"]
    t0 = time.monotonic()
    done = w.one_pass(tmp_path, sports, now=time.time(), fetch=fetch)
    took = time.monotonic() - t0
    assert set(done) == set(sports) and all((tmp_path / "scenario" / f"slate_board_{s}.json").exists() for s in sports)
    assert took < 2.5, took                      # one shared 1 s budget (plus the call in flight), not 1 s per sport
    for _ in range(6):
        w.one_pass(tmp_path, sports, now=time.time(), fetch=fetch)
    n = seen["extras"]
    w.one_pass(tmp_path, sports, now=time.time(), fetch=fetch)
    assert seen["extras"] == n                   # after repeated failures ESPN is left alone for a while
