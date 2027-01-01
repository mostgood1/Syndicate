import sys
sys.path.insert(0, "scripts")
import collect_espn_game_summaries as m


def summary():
    comp = {"competitors": [{"homeAway": "home", "team": {"id": "1", "location": "Home U"}, "rank": 5},
                            {"homeAway": "away", "team": {"id": "2", "location": "Away U"}}]}
    dr = [{"id": "d1", "team": {"id": "2"}, "isScore": True, "offensivePlays": 6, "yards": 75, "shortDisplayResult": "TD",
           "start": {"period": {"number": 1}, "clock": {"displayValue": "15:00"}, "yardLine": 75},
           "end": {"period": {"number": 1}, "clock": {"displayValue": "11:30"}, "yardLine": 0},
           "timeElapsed": {"displayValue": "3:30"}, "plays": [{"homeScore": 0, "awayScore": 7}]},
          {"id": "d2", "team": {"id": "1"}, "isScore": False, "offensivePlays": 3, "yards": 2, "shortDisplayResult": "PUNT",
           "start": {"period": {"number": 1}, "clock": {"displayValue": "11:30"}, "yardLine": 80},
           "end": {"period": {"number": 1}, "clock": {"displayValue": "10:00"}, "yardLine": 78},
           "timeElapsed": {"displayValue": "1:30"}, "plays": [{"homeScore": 0, "awayScore": 7}]}]
    pc = [{"provider": {"name": "X"}, "pointSpread": {"home": {"open": {"line": "-6.5"}, "close": {"line": "-7.5", "odds": "-110"}}},
           "total": {"over": {"open": {"line": "o49.5"}, "close": {"line": "o46.5"}}}}]
    return {"header": {"competitions": [comp]}, "drives": {"previous": dr}, "pickcenter": pc}


def test_drives_scores_and_field_position():
    r = m.drives_rows(summary(), "ncaaf", 2026, "9", {"1": "C1", "2": "C2"})
    assert r[0]["offense"] == "Away U" and r[0]["offenseConference"] == "C2" and r[0]["startYardline"] == 75
    assert (r[0]["startOffenseScore"], r[0]["endOffenseScore"], r[0]["endDefenseScore"]) == (0, 7, 0)
    assert r[1]["isHomeOffense"] and r[1]["startYardline"] == 20 and r[1]["startDefenseScore"] == 7
    assert r[1]["startTime"] == {"minutes": 11, "seconds": 30}


def test_lines():
    r = m.line_rows(summary(), "ncaaf", 2026, "9")
    assert r[0]["spread_home_open"] == -6.5 and r[0]["spread_home_close"] == -7.5 and r[0]["total_close"] == 46.5
    assert r[0]["rank_home"] == 5
