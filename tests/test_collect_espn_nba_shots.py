from scripts import collect_espn_nba_shots as m


def test_only_shooting_plays_with_coordinates():
    doc = {"plays": [{"id": "1", "shootingPlay": True, "coordinate": {"x": 24, "y": 0}, "scoringPlay": True, "scoreValue": 2,
                      "pointsAttempted": 2, "team": {"id": "18"}, "period": {"number": 1}, "clock": {"displayValue": "11:42"},
                      "participants": [{"athlete": {"id": "7"}}], "wallclock": "2026-12-25T17:10:51Z"},
                     {"id": "2", "shootingPlay": False}]}
    r = m.shots_from_summary("g", doc)
    assert len(r) == 1 and r[0]["x"] == 24 and r[0]["shooter_id"] == "7" and r[0]["wallclock"].startswith("2026")
