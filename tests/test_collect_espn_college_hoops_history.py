from scripts.collect_espn_college_hoops_history import SEASONS, compact_game, strip

SUMMARY = {
    "header": {"id": "9", "season": {"year": 2025}, "competitions": [{
        "date": "2025-02-01T18:00Z", "neutralSite": False, "conferenceCompetition": True,
        "status": {"type": {"name": "STATUS_FINAL"}},
        "competitors": [{"id": "1", "homeAway": "home", "score": "60", "linescores": [{"displayValue": "30"}, {"displayValue": "30"}]},
                        {"id": "2", "homeAway": "away", "score": "70", "winner": True, "linescores": []}]}]},
    "boxscore": {"teams": [{"team": {"id": "1", "displayName": "A", "abbreviation": "A"}}, {"team": {"id": "2", "displayName": "B", "abbreviation": "B"}}],
                 "players": [{"team": {"id": "1"}, "statistics": [{"keys": ["minutes"], "labels": ["MIN"],
                              "athletes": [{"athlete": {"id": "5", "displayName": "P"}, "starter": True, "didNotPlay": False, "stats": ["30"]}]}]}]},
    "gameInfo": {"venue": {"id": "3", "fullName": "Gym", "address": {"city": "X"}}, "attendance": 100,
                 "officials": [{"fullName": "R One", "position": {"displayName": "Referee"}, "order": 1}]},
    "plays": [{"sequenceNumber": "1", "period": {"number": 1}, "clock": {"displayValue": "19:50"}, "type": {"text": "JumpShot"},
               "team": {"id": "1"}, "awayScore": 0, "homeScore": 2, "scoringPlay": True, "scoreValue": 2,
               "participants": [{"athlete": {"id": "5"}}], "text": "P made Jumper."}],
    "pickcenter": [{"provider": {"name": "X", "logos": [1]}, "spread": -3.5}],
}


def test_compact_game_keeps_officials_venue_plays_box():
    r = compact_game(SUMMARY, "2026-12-25T00:00:00Z")
    assert r["event_id"] == "9" and r["venue"]["name"] == "Gym" and r["attendance"] == 100
    assert r["officials"] == [{"name": "R One", "role": "Referee", "order": 1}]
    assert r["plays"][0][2] == "19:50" and r["plays"][0][9] == ["5"]
    assert r["box"][0]["players"][0]["stats"] == ["30"] and r["teams"][0]["halves"] == ["30", "30"]
    assert "logos" not in str(r["pickcenter"])


def test_not_final_is_skipped_and_windows_are_ordered():
    s = {"header": {"competitions": [{"status": {"type": {"name": "STATUS_SCHEDULED"}}}]}}
    assert compact_game(s, "t") is None
    assert all(a < b for a, b in SEASONS.values())
    assert strip({"links": 1, "a": [{"images": 2, "b": 3}]}) == {"a": [{"b": 3}]}
