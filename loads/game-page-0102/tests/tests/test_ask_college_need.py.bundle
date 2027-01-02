"""College live totals, the pieces that need no fixture files: points needed, team fouls, 'X total', and which lines file the page reads."""
import json
from datetime import datetime, timezone

from syndicate.features.scenario import ncaab_talk as NC


def test_a_typed_over_says_points_needed_pace_and_team_fouls():
    g = {"home": "Old Dominion", "away": "Charleston Southern", "home_fouls_half": 8, "away_fouls_half": 5}
    t = NC.need_line(g, "over", 160.5, 141.0, 5.13, 34.87, 2, 1)
    assert "needs 20 more points" in t and "3.9 a minute against 4.0 a minute so far" in t
    assert "Old Dominion 8" in t and "one team is in the bonus" in t
    u = NC.need_line(g, "under", 160.5, 141.0, 5.13, 34.87, 0 + 2, 0)
    assert "afford only 19 more points" in u and "neither team is in the bonus" in u


def test_a_team_name_and_the_word_total_shows_the_lines():
    assert NC.understand("Old Dominion total", None, None)["intent"] == "view"
    assert NC.understand("Old Dominion over 160.5 at -125, $100", None, None)["intent"] != "view"


def test_the_college_page_reads_the_college_lines_file_not_the_nfl_one(tmp_path, monkeypatch):
    from syndicate.blueprints import scenario as S
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    sc = tmp_path / "scenario"
    sc.mkdir()
    at = datetime.now(timezone.utc).isoformat()
    entry = {"g": {"line": 150.5, "fresh": True, "at": at, "book": "draftkings", "books": []}}
    (sc / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {"401": entry}}))
    assert S._live_total_lines("401", "live_total_lines_ncaab.json")["g"]["line"] == 150.5
    assert S._live_total_lines("401") == {}
