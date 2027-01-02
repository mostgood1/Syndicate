import sys
sys.path.insert(0, "scripts")
import collect_nba_referee_assignments as m

PAGE = ("<p>NBA Referee Assignments January 1, 2027 Referee assignments are posted at approximately 9:00am ET each game day. "
        "Game Crew Chief Referee Umpire Alternate San Antonio @ Washington Ray Acosta (#54) Jason Goldenberg (#35) Tyler Ricks (#95) "
        "Boston @ Utah John Goble (#10) John Butler (#30) JD Ralls (#80) Mo Alt (#1) "
        "G League Referee Assignments January 1, 2027 Game Crew Chief Wisconsin @ Laketown Quincy Smith (#39) Jason Alabanza (#10) Jacob Lear (#53)</p>")


def test_parse_and_change_only(tmp_path):
    d, g = m.parse(PAGE)
    assert d == "January 1, 2027" and len(g) == 2
    assert g[0]["away"] == "San Antonio" and g[0]["home"] == "Washington" and g[0]["umpire"] == "Tyler Ricks"
    assert g[1]["alternate"] == "Mo Alt"
    assert "new rows 2" in m.run(str(tmp_path), PAGE)
    assert "new rows 0" in m.run(str(tmp_path), PAGE)
    assert m.run(str(tmp_path), "<p>nothing</p>").startswith("ERROR")
