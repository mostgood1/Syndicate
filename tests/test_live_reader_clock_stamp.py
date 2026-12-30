import json
from datetime import datetime, timezone

from syndicate.features.live_reader import clock_stamp as C

BOARD = {"events": [
    {"id": "1", "status": {"period": 2, "clock": 635.0, "displayClock": "10:35", "type": {"state": "in"}},
     "competitions": [{"competitors": [{"homeAway": "home", "score": "3", "team": {"displayName": "Denver Broncos"}}, {"homeAway": "away", "score": "3", "team": {"displayName": "Buffalo Bills"}}]}]},
    {"id": "2", "status": {"period": 0, "clock": 0, "type": {"state": "pre"}}, "competitions": [{"competitors": []}]}]}
NOW = datetime(2026, 12, 25, 22, 0, tzinfo=timezone.utc)


def test_off_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("SYNDICATE_QUOTE_CLOCK_STAMP", raising=False)
    assert C.stamp("nfl", BOARD, tmp_path, NOW) == 0 and not list(tmp_path.rglob("*.jsonl"))


def test_on_writes_live_games_only(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_QUOTE_CLOCK_STAMP", "1")
    assert C.stamp("nfl", BOARD, tmp_path, NOW) == 1
    f = next(tmp_path.rglob("*.jsonl"))
    r = json.loads(f.read_text().strip())
    assert (r["period"], r["clock_seconds"], r["home_score"], r["away"]) == (2, 635.0, "3", "Buffalo Bills")


def test_new_sports_have_scoreboards_and_soccer_minute(tmp_path, monkeypatch):
    for sport in ("nhl", "ncaab", "wncaab"):
        assert C.scoreboard_url(sport)
    assert C.scoreboard_url("soccer") is None and "eng.1" in C.scoreboard_url("soccer", "eng.1")
    assert [C.soccer_minute(x) for x in ("67'", "45'+3'", "90'+6'", "HT", None)] == [67, 48, 96, None, None]
    monkeypatch.setenv("SYNDICATE_QUOTE_CLOCK_STAMP", "1")
    board = {"events": [{"id": "9", "status": {"period": 2, "clock": 4020.0, "displayClock": "67'", "type": {"state": "in"}},
                         "competitions": [{"competitors": [{"homeAway": "home", "score": "1", "team": {"displayName": "A"}}, {"homeAway": "away", "score": "0", "team": {"displayName": "B"}}]}]}]}
    assert C.stamp("soccer", board, tmp_path, NOW, league="eng.1") == 1
    r = json.loads(next(tmp_path.rglob("*.jsonl")).read_text().strip())
    assert (r["league"], r["minute"], r["period"]) == ("eng.1", 67, 2)
