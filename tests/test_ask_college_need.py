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


def _need(side, line, score, mins, elapsed):
    return NC.need_line({"home": "A", "away": "B"}, side, line, score, mins, elapsed, 2, 0)


def test_an_under_allowed_rate_above_the_pace_helps_the_under():
    # 152 points after 20 min = 7.6 a minute so far; under 231.5 at 3:41 left of a 40-minute game is not the NBA, so build it in college terms:
    # score 60 after 28 minutes (2.14 a minute so far); under 80.5 can still take 20 in 12 minutes = 1.7 a minute: BELOW the pace, the game must slow down
    slow = _need("under", 80.5, 60, 12.0, 28.0)
    assert "below the pace so far, so the game has to slow down" in slow and "helps the under" not in slow
    # under 100.5: room 40 in 12 minutes = 3.3 a minute, ABOVE the 2.14 pace: that is room for the under
    roomy = _need("under", 100.5, 60, 12.0, 28.0)
    assert "above the pace so far, which helps the under" in roomy and "has to slow down" not in roomy


def test_an_over_needing_more_than_the_pace_must_speed_up_and_less_helps_it():
    assert "the game has to speed up" in _need("over", 100.5, 60, 12.0, 28.0)
    assert "which helps the over" in _need("over", 70.5, 60, 12.0, 28.0)


def test_a_hedge_line_that_leaves_a_gap_is_a_double_loss_not_a_middle():
    from syndicate.features.scenario import hedge as HG
    # under 229.5 hedged with over 231.5: finals of 230 and 231 lose BOTH
    assert HG.line_gap("under", 229.5, 231.5) == 2
    # over 229.5 with under 231.5: finals of 230 and 231 win BOTH (a middle): no loss gap
    assert HG.line_gap("over", 229.5, 231.5) == 0
    # a Minnesota win by 6, 7 or 8 loses both MIN -8.5 and DEN +5.5: three results
    assert HG.line_gap("over", 8.5, 5.5) == 3   # margin 6, 7, 8: over 8.5 loses (x<8.5) and under 5.5 loses (x>5.5)


def test_the_college_exit_plan_only_hedges_at_the_same_line_so_it_leaves_no_gap():
    out = NC.exit_plan({"home": "A", "away": "B"}, {"price": -110, "stake": 100, "side": "under", "line": 148.5}, 0.55,
                       {"games": {}}, 4.0)
    text = " ".join(b.get("text", "") for b in out)
    assert "at the same line" in text
