"""The injuries/weather reader: stale file = missing, absent is never healthy, one source says unconfirmed, ESPN's inactive flag is worded as ESPN's."""
import json
from datetime import datetime, timedelta, timezone

from syndicate.features.scenario import game_status as GS
from syndicate.features.scenario import ticket_talk as T

NOW = datetime(2026, 12, 27, 23, 0, tzinfo=timezone.utc)
GAME = {"event_id": "E1", "home": "Chicago Bears", "away": "Green Bay Packers", "home_abbr": "CHI", "away_abbr": "GB"}


def doc(built="2026-12-27T22:47Z", inactives=None):
    return {"built": built, "abbr_map": {"LAR": "LA"}, "games": {"GB @ CHI": {
        "event_id": "1", "roof": "outdoors", "weather": {"status": "forecast", "temp_f": 28.4, "wind_mph": 17.2, "gust_mph": 26, "precip_pct": 40, "sky": "Snow"},
        "teams": {"GB": {"injuries": [{"name": "Josh Jacobs", "pos": "RB", "status": "Questionable", "list": "report", "confirmed": False, "injury": "Ankle", "inactive": False},
                                       {"name": "Some Lineman", "pos": "OT", "status": "Out", "list": "report", "confirmed": True, "injury": "Knee", "inactive": True}], "inactives": inactives},
                  "CHI": {"injuries": [{"name": "Rome Odunze", "pos": "WR", "status": "Out", "list": "reserve", "confirmed": False, "injury": "Foot", "inactive": True}], "inactives": inactives}}}}}


def put(tmp_path, d):
    (tmp_path / "scenario").mkdir(exist_ok=True)
    (tmp_path / "scenario" / "nfl_status.json").write_text(json.dumps(d))
    GS._cache.update(mtime=None)


def test_a_file_built_over_three_hours_ago_is_missing_and_a_fresh_one_loads(tmp_path):
    put(tmp_path, doc("2026-12-27T19:00Z"))
    assert GS.load(tmp_path, now=NOW) is None
    put(tmp_path, doc())
    assert GS.load(tmp_path, now=NOW)["games"]
    assert GS.load(tmp_path / "nowhere", now=NOW) is None


def test_weather_and_the_game_lookup_with_the_files_abbreviations(tmp_path):
    put(tmp_path, doc()); d = GS.load(tmp_path, now=NOW)
    e = GS.entry(d, GAME)
    assert "28\u00b0F" in GS.weather_text(e) and "wind 17 mph (gusts 26)" in GS.weather_text(e)
    assert GS.entry(d, {**GAME, "home_abbr": "LA"}) is None                 # not in the file: nothing is guessed


def test_injury_line_names_unconfirmed_and_never_calls_an_absent_player_healthy(tmp_path):
    put(tmp_path, doc()); d = GS.load(tmp_path, now=NOW); e = GS.entry(d, GAME)
    txt = GS.injuries_text(e, d, GAME, lambda n, p, t: p in ("RB", "WR"))
    assert "Josh Jacobs (RB) questionable" in txt and "unconfirmed: one source" in txt and "Rome Odunze (WR) inactive per ESPN" in txt
    assert "Some Lineman" not in txt and "check the team report" in txt
    none = GS.injuries_text(e, d, GAME, lambda n, p, t: False)
    assert "not on the report, not that everyone is healthy" in none and "not announced yet" in none


def test_a_listed_player_on_a_ticket_gets_a_caution(tmp_path):
    put(tmp_path, doc()); d = GS.load(tmp_path, now=NOW); e = GS.entry(d, GAME)
    c = GS.caution_for(e, d, "GB", "Josh Jacobs")
    assert "questionable (Ankle; unconfirmed: one source)" in c and "assumes he plays" in c
    assert GS.caution_for(e, d, "GB", "Jordan Love") is None
    out = GS.caution_for(e, d, "CHI", "Rome Odunze")
    assert "ESPN lists him inactive" in out and "check the team report" in out and "none of the 190" in out and "probably will not" in out
    assert "Questionable means uncertain, not out" in c and "in week 16 about 6 in 10" in c and "one week of data" in c        # measured wording, and no 'out' wording for a questionable player
    assert "not expected" not in c and "probably will not" not in c
    assert "in week 16 five regulars got no snaps without being listed" in GS.injuries_text(GS.entry(d, GAME), d, GAME, lambda n, p, t: False)


def test_story_uses_the_status_file_when_fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    put(tmp_path, doc(built=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")))
    lines = T.story_text(GAME, {"spread": -3.2, "total": 47.5})
    if len(lines) >= 3:           # the fixture team-form file carries both teams
        assert "Weather: 28\u00b0F" in lines[-1] and "Injuries (read" in lines[-1]
